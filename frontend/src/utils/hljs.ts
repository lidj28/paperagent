/**
 * highlight.js 瘦身入口
 *
 * lib/common 仅打包约 40 种常用语言（~250KB），替代完整包（~970KB）。
 * 未注册语言经 getLanguage() 守卫自动降级到 highlightAuto（在已注册语言中检测）。
 * 论文场景补注册 latex。新增语言在此统一注册。
 */
import hljs from 'highlight.js/lib/common'
import latex from 'highlight.js/lib/languages/latex'

hljs.registerLanguage('latex', latex)
// tex 是 latex 的常见别名（arXiv 代码块常用）
hljs.registerLanguage('tex', latex)

export default hljs
