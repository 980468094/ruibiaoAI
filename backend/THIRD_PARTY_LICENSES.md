# 第三方组件与许可证

本项目基于多个开源项目构建。以下列出随源码一起分发（vendored）或作为直接依赖使用的第三方组件及其许可证。运行时通过 npm / PyPI 安装的依赖，其许可证文本随各自安装包提供。

## 随源码分发的组件

| 组件 | 位置 | 许可证 | 版权/来源 |
| --- | --- | --- | --- |
| django-vue3-admin | `backend/dvadmin/`、`web/src/`（基础框架部分） | Apache-2.0（上游仓库 LICENSE；上游 package.json 标注为 MIT） | Copyright 2021 李强 — https://gitee.com/huge-dream/django-vue3-admin |
| vue-next-admin | `web/src/`（布局与部分组件） | MIT | https://lyt-top.gitee.io/vue-next-admin-doc-preview/ |
| Vditor | `web/public/vditor/` | MIT | 见 `web/public/vditor/LICENSE` |
| MathJax | `web/public/vditor/dist/js/mathjax/` | Apache-2.0 | 见 `web/public/vditor/dist/js/mathjax/LICENSE` |
| Swagger UI | `backend/static/drf-yasg/swagger-ui-dist/` | Apache-2.0 | 见同目录 `LICENSE` 与 `NOTICE` |
| Redoc | `backend/static/drf-yasg/redoc/`、`redoc-old/` | MIT | 见同目录 `LICENSE` |
| Mammoth.js | `docs/demo-docx2html/mammoth.min.js` | BSD-2-Clause | 见 `docs/demo-docx2html/LICENSE-mammoth.txt` |
| GitHub Copilot CLI（构建期从 npm 安装，不入库） | npm 包 `@github/copilot`（`backend/Dockerfile` 中钉死版本） | GitHub Copilot CLI License（专有，非开源） | Copyright GitHub, Inc. — 许可证全文见 `LICENSES/GitHub-Copilot-CLI-LICENSE.md` |
| iconfont（dvadmin 图标集） | `web/src/assets/iconfont/` | 随 dvadmin 项目分发（MIT/Apache-2.0 同上游） | django-vue3-admin |
| vue-next-admin 图标字体 | `web/src/assets/iconfont-vn/`（本地随包分发，原 `at.alicdn.com/t/font_2298093_*.css`） | MIT | 随 vue-next-admin 分发 |
| Font Awesome 4.7 | npm 依赖 `font-awesome` | 字体 SIL OFL 1.1，CSS MIT | https://fontawesome.com/ |

## 通过包管理器安装的主要依赖

| 组件 | 许可证 |
| --- | --- |
| Django / Django REST Framework / SimpleJWT | BSD-3-Clause |
| Vue 3 / Pinia / Vue Router / Vite | MIT |
| Element Plus / FastCrud | MIT |
| Tiptap / ProseMirror | MIT |
| Milvus（pymilvus） | Apache-2.0 |
| MinIO SDK | Apache-2.0 |
| pypdfium2 / PDFium | Apache-2.0（pypdfium2）/ BSD-3-Clause（PDFium） |
| github-copilot-sdk | MIT |

## 非开源组件（构建期获取，不随仓库分发）

**GitHub Copilot CLI**（npm 包 `@github/copilot`，`backend/Dockerfile` 的 `ARG COPILOT_CLI_VERSION` 钉死版本）为 GitHub 的专有软件，适用《GitHub Copilot CLI License》（全文见 `LICENSES/GitHub-Copilot-CLI-LICENSE.md`）。

- **仓库不存放该二进制**：它体积 170MB，超过 GitHub 单文件 100MB 上限，且属于第三方专有软件。镜像构建时从官方 npm 包安装，作为应用的一部分使用，不对外单独分发。
- **无需 GitHub 账号或 Copilot 订阅**：应用通过自定义 OpenAI 兼容 provider 调用模型（`config.ini` 的 `[llm]` 段），不经过 GitHub 服务。仅当未配置 provider 时，会话才回落到需要 GitHub 认证的默认通道；此种情况下仍按该许可证第 8 条遵守 GitHub 服务条款与 Copilot 条款。
- 升级版本时需核对新版本 `LICENSE.md` 是否变化，并同步本目录下的许可证文本。
- 应用自身以 Apache-2.0 发布（见根目录 `LICENSE`），与本组件相互独立。

## 已移除的 AGPL 组件

以下组件曾以源码形式内置于仓库，因 AGPL-3.0 与闭源 SaaS 分发存在冲突，已移除：

- **PasteMD**（`backend/paste_md/`，AGPL-3.0）：HTML→DOCX 转换改为直接调用 Pandoc CLI（`backend/zhibiao/Util/export_styles.py`）。
- **MinerU 本地解析管线**（`backend/zhibiao/Util/mineru.py` 中复制的 MinerU/Opendatalab 代码，AGPL-3.0）：已删除，PDF 解析统一走 MinerU 精准解析云 API（`backend/zhibiao/Util/mineru_api.py`），不再引入 `mineru` Python 包。使用云 API 时请遵守 mineru.net 的服务条款。
- **PyMuPDF**（AGPL-3.0）：PDF 转页图、取页数、取文本三处调用已全部改用 pypdfium2（PDFium，宽松许可），不再依赖 PyMuPDF。

## 外部服务

- **MinerU 精准解析云 API**（https://mineru.net）— 需遵守其服务条款与隐私政策。
- **阿里云/百度 OCR 等** — 按各服务协议使用。

## 维护提示

- 新增随源码分发的第三方代码或资源时，请同时补充其许可证文本到对应目录，并更新本文件。
- 从上游同步 dvadmin 代码时，保留 `NOTICE` 与本文件中的归属声明。
