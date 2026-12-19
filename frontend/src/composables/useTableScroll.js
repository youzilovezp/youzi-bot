/**
 * 表格滚动位置：刷新不丢，组件重建也不丢。
 *
 * 先厘清一件容易搞错的事：**同一个表格组件内**数据换一批时，
 * 位置不会丢。vxe-table 4.24 自己在 props.data 变化时用内部的
 * lastScrollTop 调 restoreScrollLocation() 还原（table.js:3870，
 * util.js:581），而 scrollToTopOnChange 不在 vxe 的默认配置里，
 * 所以默认就是还原。实测：滚到 1176 → 刷新 → 还是 1176，视口顶行不变。
 *
 * 真正会丢的是**组件重建**：vxe-table 是新实例，lastScrollTop 归零。
 * 实测：/follow-ups?view=table 滚到 1176 → 切到别的路由 → 切回来
 * → scrollTop = 0，之前看的那一行跑到了屏幕外。
 *
 * 这个 composable 处理的就是这件事：
 *   1. 组件挂载时，如果这个表有记过的位置，恢复它；
 *   2. 组件卸载前，把当前位置记下来。
 *
 * 键（key）是业务标识，不是 DOM 引用 —— 组件重建后 DOM 是新的，
 * 但「这是哪个表」没变。调用方给一个稳定的字符串，比如 'follow-ups'。
 *
 * 用法：
 *   const { tableRef } = useTableScroll(followUps, 'project-detail-followups')
 *   <vxe-table ref="tableRef" ... />
 */

import { nextTick, onBeforeUnmount, onMounted, ref, unref, watch } from 'vue'

const KEY_PREFIX = 'pmtool_table_scroll'
const STORE_KEY = 'pmtool_table_scroll_positions'

function readStore() {
  try {
    return JSON.parse(sessionStorage.getItem(STORE_KEY) || '{}')
  } catch {
    return {}
  }
}

function writeStore(map) {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(map))
  } catch {
    /* 隐私模式 / 配额满：忽略 */
  }
}

/** 表格滚动容器：vxe-table 4.x 的纵向滚动在这个元素上，
 *  不是 .vxe-table--body-wrapper（那个是 hidden 的外壳）。 */
const SCROLLER_SELECTOR = '.vxe-table--body-inner-wrapper'

function scrollElOf(tableRoot) {
  if (!tableRoot) return null
  // vxe 组件实例没有暴露 DOM 根，用 $el 拿；退一步用全局查询。
  const root = tableRoot.$el || tableRoot
  if (root && root.querySelector) {
    const el = root.querySelector(SCROLLER_SELECTOR)
    if (el) return el
  }
  return null
}

/**
 * @param {import('vue').Ref} dataRef 表格数据（行），变了说明内容换了一批
 * @param {import('vue').Ref|string} key 业务标识，用于跨组件重建记位置。
 *   可以是字符串，也可以是 computed（键里带项目 id 之类）。
 */
export function useTableScroll(dataRef, key) {
  const tableRef = ref(null)

  // key 可能是 computed，存/取都用当时的实际值
  const keyOf = () => (typeof key === 'function' ? key() : unref(key))

  // **键在 setup 时就固定下来**，不再每次现读。
  //
  // 为什么：computed 是惰性的 —— 不读就不算。卸载时（onBeforeUnmount）
  // 才第一次去读，路由已经切走了，`route.params.id` 变成 undefined，
  // 于是存进去的键是「project-detail-followups:undefined」——
  // 所有项目的表都挤到同一个键上，回来时互相盖，位置永远丢。
  //
  // 实测：setup 时读是「project-detail-followups:ec803fb3-...」（对的），
  // 卸载时读变成「...:undefined」（错的）。
  //
  // 所以这里 setup 时求值一次存住；键里带项目 id 正是为了区分不同项目的表，
  // 固定住并不影响这个语义 —— 组件重建时 key 参数会重新求值成新项目的 id。
  const fixedKey = keyOf()
  const storeKeyOf = () => `${KEY_PREFIX}:${fixedKey}`

  // 数据换一批前记下的位置，等数据落地后写回去（见文件末尾的 watch）
  //
  // 为什么用「滚动事件里持续记」而不是「数据变化时记」：
  // 数据变化时 vxe 已经把容器重置到顶部了（实测 pre-flush watcher 读到的
  // scrollTop 是 0，不是原来的 288），那时候再记已经晚了。
  //
  // 但滚动事件本身也会被那次重置触发（scrollTop 480 → 0），
  // 所以不能照单全收：**位置归零时不算数**。
  //
  // 怎么分辨「用户自己滚回了顶部」和「vxe 把容器清空了」？
  // 靠**用户手势**：滚轮 / 触摸 / 方向键才表示「用户想滚」。
  // vxe 清空容器是数据换批后把 scrollTop 设成 0，前面没有任何用户手势。
  //
  // 注意不能用 isTrusted 分：实测 vxe 那次归零的 scroll 事件
  // **也是 trusted=true**（浏览器把布局变化引发的滚动也算可信），
  // 所以那条路走不通。
  //
  // 判据：scroll 事件发生时，**最近**有没有过用户滚动手势。
  // 点按钮（pointerdown）会把手势标记清掉 —— 用户点了「开始处理」
  // 就不是在滚动，后面那次归零是数据重置造成的。
  let lastTop = 0
  let userScrollAt = 0

  function markUserScroll() {
    userScrollAt = Date.now()
  }

  function clearUserScroll() {
    userScrollAt = 0
  }

  function trackScroll() {
    const el = scrollElOf(tableRef.value)
    if (!el) return
    if (Date.now() - userScrollAt > 400) {
      // 没有用户手势 → 这是代码滚动（vxe 清空容器），不是用户的选择
      return
    }
    lastTop = el.scrollTop
  }

  function saveNow() {
    const el = scrollElOf(tableRef.value)
    if (!el) return
    const map = readStore()
    map[storeKeyOf()] = el.scrollTop
    writeStore(map)
  }

  function restore() {
    const saved = readStore()[storeKeyOf()]
    if (typeof saved !== 'number' || saved <= 0) return
    const el = scrollElOf(tableRef.value)
    if (!el) return
    // 等内容够高才滚得动。表格刚挂上时行还没渲染，
    // 容器高度是 0，这时候设 scrollTop 会被浏览器丢掉。
    // 用「可滚距离够不够」当判据，而不是数帧数 —— 数据慢的时候
    // 20 帧不够，用轮询 + 超时更稳。
    let deadline = Date.now() + 3000
    const tryRestore = () => {
      const max = el.scrollHeight - el.clientHeight
      if (max >= saved - 1) {
        el.scrollTop = Math.min(saved, Math.max(max, 0))
        return
      }
      if (Date.now() > deadline) {
        // 内容始终没到那么高（数据变少了）：滚到能滚的最远处
        el.scrollTop = Math.max(max, 0)
        return
      }
      requestAnimationFrame(tryRestore)
    }
    requestAnimationFrame(tryRestore)
  }

  // 表格挂上就还原。
  //
  // 不能只在 onMounted 里还原：表格常常是 v-if 出来的（切换视图 / 切 tab），
  // 父组件 mounted 时表格还不存在，还原等于没做。
  // 盯 tableRef 本身，表格一挂上来就还原，时机刚好。
  // （滚动监听的挂载也在这里，见文件末尾的 watch —— 同一个 tableRef 只挂一次。）

  // 数据到了再还原一次：表格挂上时行还没渲染出来，
  // 容器高度是 0，那时候设 scrollTop 会被浏览器丢掉。
  //
  // 数据换一批：等落地后写回位置。
  if (dataRef) {
    watch(
      dataRef,
      () => {
        nextTick(() => {
          restore()
          // 数据换一批时把之前记下的位置写回去。
          // vxe 会在数据落地后把容器重置到顶部（clearScroll），
          // 所以要等它重置完再写 —— 多等一帧。
          if (lastTop) {
            requestAnimationFrame(() => {
              const el = scrollElOf(tableRef.value)
              if (el) {
                const max = el.scrollHeight - el.clientHeight
                el.scrollTop = Math.min(lastTop, Math.max(max, 0))
              }
            })
          }
        })
      },
      { flush: 'post' },
    )
  }

  onBeforeUnmount(() => {
    saveNow()
  })

  // 同一个表格内数据换一批（判打回/判通过后列表原地刷新）：
  // **位置会丢** —— 实测滚到 288，点「开始处理」刷新后变 0。
  //
  // 原先以为 vxe 自己会还原（table.js:3870 → util.js:581
  // restoreScrollLocation），实测不成立：那条路径要求 lastScrollTop 非 0，
  // 而 clearScroll()（util.js:593 的 else 分支）会把它清成 0，
  // 于是 restoreScrollLocation 拿到 0 又调 clearScroll，位置彻底归零。
  //
  // 也不能靠「数据变化时读一次旧位置」：实测 pre-flush 的 watcher 读到的
  // scrollTop 已经是 0 了 —— vxe 在 watcher 之前就把容器清空了。
  //
  // 所以改成**滚动时持续记**：任何时刻 lastTop 都是当前位置，
  // 数据换一批之后把它写回去就行。
  function attachScrollTracker(t) {
    const el = scrollElOf(t)
    if (!el) return
    el.addEventListener('scroll', trackScroll, { passive: true })
    // 用户滚动手势：滚轮、触摸拖、方向键 —— 只有这些算「用户想滚」。
    el.addEventListener('wheel', markUserScroll, { passive: true })
    el.addEventListener('touchstart', markUserScroll, { passive: true })
    el.addEventListener('keydown', markUserScroll, { passive: true })
    // 点按钮（点「开始处理」等）→ 之后那次归零是数据重置，不是用户在滚。
    // 挂在 document 上：按钮在表格外面（工具栏），挂到表格上收不到。
    document.addEventListener('pointerdown', clearUserScroll, { passive: true })
  }

  watch(
    tableRef,
    (t) => {
      if (!t) return
      attachScrollTracker(t)
      // 等 vxe 把行渲染出来，否则容器高度还是 0，滚不动
      nextTick(() => {
        nextTick(() => restore())
      })
    },
    { flush: 'post' },
  )

  // 表格被隐藏（v-show）时把位置存下来，重新显示时还原。
  //
  // 项目详情页的 tab 用的是 v-show，不是 v-if：
  // 组件不卸载，onBeforeUnmount 不触发，所以「切走再切回来」
  // 之前的位置没被存下来（实测 440 -> 0）。
  //
  // 这里盯表格容器在文档里是否可见：不可见时存，可见时还原。
  // 用 ResizeObserver 不够 —— display:none 的切换不触发 resize。
  if (typeof MutationObserver !== 'undefined') {
    let wasVisible = true
    const observer = new MutationObserver(() => {
      const el = scrollElOf(tableRef.value)
      if (!el) return
      const visible = !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
      if (visible === wasVisible) return
      wasVisible = visible
      if (visible) {
        restore()
      } else {
        saveNow()
      }
    })
    onMounted(() => {
      const el = scrollElOf(tableRef.value)
      const target = el?.parentElement
      if (target) {
        observer.observe(target, {
          attributes: true,
          attributeFilter: ['style', 'class'],
          subtree: true,
        })
      }
    })
    onBeforeUnmount(() => observer.disconnect())
  }

  return { tableRef, saveScroll: saveNow, restoreScroll: restore }
}
