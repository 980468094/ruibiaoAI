# 变更日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-07

首个开源版本。

### 新增

- 标书智能编写：招标文件解析、目录节点分类（技术/商务/资格）、逐章流式写作、
  暂停/续写、字数预算、Mermaid 图表渲染。
- 资信库：企业基本信息、资质、业绩、财务、人员证书的结构化台账，写作时确定性注入。
- 知识库：文档解析切块入 Milvus，向量 + 关键词混合检索 + BM25 重排，支持按 `file_type` 过滤。
- 个人图库：上传、OCR / 视觉模型打标、语义检索、写作按章节配图。
- 付费与额度：手机号验证码登录、额度扣减、支付宝当面付下单与回调对账。
- 系统管理：用户/部门/角色/按钮权限、字典、附件、操作日志。
- 部署：`docker compose` 全自包含（MySQL / Redis / Milvus / embedding），
  一键 `./deploy.sh docker` 构建 + 打不可变标签 + 健康检查 + 回滚。

### 说明

- 数据库迁移文件不随仓库分发，容器启动时自动生成并执行。
- GitHub Copilot CLI 二进制不入库，镜像构建期从官方 npm 包按钉死版本安装。
- 已移除历史上内置的 AGPL 组件（PasteMD、MinerU 本地管线、PyMuPDF），
  分别改为 Pandoc CLI、MinerU 云 API、pypdfium2。
