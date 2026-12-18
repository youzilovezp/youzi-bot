"""不可变时间戳触发器：rejected_at / resolved_at / verified_at 一经写入不可改。

语义边界（重要）：
    **只拦「改已存在的值」，不拦「首次写入」**。
    follow_up 创建时 resolved_at 为 NULL，修完写 resolved_at 是合法的首次写入；
    但写成非 NULL 之后再改（哪怕改成一分钟之后）就必须被拒，纠错只能走 supersede。

为什么要 DB 触发器而不是只在应用层校验：
    方案 3.5 要求这些字段「写入后不可改」，纠错只能走 supersede（写新记录）。
    应用层校验会被直接改库、导入脚本绕过；触发器是真正的兜底。
    触发时抛异常 → 任何路径都改不动（含手写 SQL）。
"""

from __future__ import annotations

IMMUTABLE_TIMESTAMP_SQL = """
CREATE OR REPLACE FUNCTION pmtool_block_immutable_timestamp()
RETURNS trigger AS $$
BEGIN
    -- 纠错命令（correct_rejection_time）在同事务里 SET LOCAL 打开这个开关，
    -- 且必须同时写审计；其它任何路径（含手写 SQL）开关是关的 → 改不动。
    IF current_setting('pmtool.allow_ts_correction', true) = 'on' THEN
        RETURN NEW;
    END IF;
    IF OLD.rejected_at IS NOT NULL AND NEW.rejected_at IS DISTINCT FROM OLD.rejected_at THEN
        RAISE EXCEPTION 'rejected_at is immutable (use supersede/correction instead)';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_rejections_immutable ON rejections;
CREATE TRIGGER trg_rejections_immutable
    BEFORE UPDATE ON rejections
    FOR EACH ROW EXECUTE FUNCTION pmtool_block_immutable_timestamp();
"""


IMMUTABLE_FOLLOWUP_TIMESTAMP_SQL = """
CREATE OR REPLACE FUNCTION pmtool_block_immutable_followup_timestamp()
RETURNS trigger AS $$
BEGIN
    IF OLD.resolved_at IS NOT NULL AND NEW.resolved_at IS DISTINCT FROM OLD.resolved_at THEN
        RAISE EXCEPTION 'resolved_at is immutable';
    END IF;
    IF OLD.verified_at IS NOT NULL AND NEW.verified_at IS DISTINCT FROM OLD.verified_at THEN
        RAISE EXCEPTION 'verified_at is immutable';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_follow_ups_immutable ON follow_ups;
CREATE TRIGGER trg_follow_ups_immutable
    BEFORE UPDATE ON follow_ups
    FOR EACH ROW EXECUTE FUNCTION pmtool_block_immutable_followup_timestamp();
"""


DROP_IMMUTABLE_SQL = """
DROP TRIGGER IF EXISTS trg_rejections_immutable ON rejections;
DROP TRIGGER IF EXISTS trg_follow_ups_immutable ON follow_ups;
DROP FUNCTION IF EXISTS pmtool_block_immutable_timestamp();
DROP FUNCTION IF EXISTS pmtool_block_immutable_followup_timestamp();
"""


__all__ = [
    "IMMUTABLE_TIMESTAMP_SQL",
    "IMMUTABLE_FOLLOWUP_TIMESTAMP_SQL",
    "DROP_IMMUTABLE_SQL",
]
