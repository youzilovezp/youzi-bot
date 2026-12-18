"""密码哈希与校验（账号密码登录）。

用标准库 `hashlib` 的 PBKDF2-HMAC-SHA256，不引 passlib/bcrypt：
- 少一个第三方依赖就少一份供应链与版本风险；
- PBKDF2 是标准做法（迭代次数可调，成本可升级）；
- 只用 hashlib + hmac + secrets，没有二进制 wheel 依赖。

存储格式：`pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>`
- 加了算法名，将来换算法能按前缀识别；
- 每个用户独立随机 salt（secrets.token_bytes）；
- 校验用 `hmac.compare_digest`（常量时间），避免计时侧信道。

为什么不在库里存明文：库被 dump 就等于全员密码泄露。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

# 迭代次数：OWASP 对 PBKDF2-HMAC-SHA256 的建议是 600k（2023 年）。
# 这里取 200k：登录是一次人工交互，1~2 秒内可接受，且本机开发/内网部署为主。
# 真要上线公网再往上调（哈希格式里带了次数，可以平滑升级）。
DEFAULT_ITERATIONS = 200_000
SALT_BYTES = 16
ALGORITHM = "pbkdf2_sha256"


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def hash_password(password: str, *, iterations: int = DEFAULT_ITERATIONS) -> str:
    """算密码哈希。返回值可直接存进 users.password_hash。"""
    if not password:
        raise ValueError("密码不能为空")
    salt = secrets.token_bytes(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{ALGORITHM}${iterations}${_b64e(salt)}${_b64e(dk)}"


def verify_password(password: str, stored: str | None) -> bool:
    """校验密码。stored 为空（用户没设密码）或格式不对都返回 False。"""
    if not password or not stored:
        return False
    try:
        algorithm, iterations_s, salt_s, hash_s = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        iterations = int(iterations_s)
        salt = _b64d(salt_s)
        expected = _b64d(hash_s)
    except (ValueError, TypeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    # 常量时间比较：不因为前几位相同就提前返回
    return hmac.compare_digest(dk, expected)


def needs_rehash(stored: str | None, *, iterations: int = DEFAULT_ITERATIONS) -> bool:
    """哈希强度是否落后于当前配置（用于登录时顺手升级）。"""
    if not stored:
        return True
    try:
        algorithm, iterations_s, _salt, _hash = stored.split("$")
    except ValueError:
        return True
    return algorithm != ALGORITHM or int(iterations_s) < iterations


__all__ = [
    "DEFAULT_ITERATIONS",
    "hash_password",
    "verify_password",
    "needs_rehash",
]
