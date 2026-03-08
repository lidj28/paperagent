## 1. 开发注意事项
- cherry-studio 为客户端参考实现
- python 环境 为 conda 的 paperagent，powershell用不了conda activate，得有command prompt
- 修复 bug 以"达到预期功能"为准，不只是"跑通"
- 不允许只写架空/未接入的代码
- 一次只完成一个功能，确保可验收后再推进
- 不要使用端口8000，5173，那里跑着其它程序，目前项目前端端口5000，后端8200
- 不能kill 所有python进程，我的电脑还跑着其它程序
- 你可以用 playwright mcp 调试
- 前端风格应该统一

## 2. 项目定位
- 现在基础设施 pdf-reader， skill， mcp，assistant 和 knowledge 已经基本完成
- 基于基础设施设计协助阅读论文的 agent 系统
- 用户可以设置特定的时间段进行论文爬取，爬取范围目前限制在计算机相关领域，特别是人工智能
- agent 系统分析论文后给出评分和报告，并推荐用户阅读，分析要有深度，不能停在表面
- 用户可以选择进入pdf-reader 进行深度阅读
- 我们的 agent 系统要经过严格设置，支持各种 skill，mcp 和 knowledge 的调用，当然也支持联网搜索，不要写死提示词，让agent有需要时自行调用
- agent 系统的自提升，随着阅读越来越多的论文，agent 系统会查阅自己的论文数据库（可能需要设置查询阈值，避免无限查询，或者消耗过多token），进行相关的对比引用等