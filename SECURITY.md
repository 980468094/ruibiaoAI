# 安全策略

## 报告漏洞

**不要开公开 Issue。** 请通过以下方式私下联系维护者：

- 邮件：`security@example.com`（发布前替换为真实邮箱）
- 或在 GitHub 仓库使用「Report a vulnerability」（Security → Advisories）

请尽量提供：受影响的版本/提交、复现步骤、影响面（是否需要登录、是否能拿到他人数据）、
以及你建议的修复方向。我们会在 7 天内确认收到，并在修复发布后致谢（除非你要求匿名）。

## 支持范围

| 版本 | 安全更新 |
| --- | --- |
| 最新 release（v1.x） | 支持 |
| main 分支 | 支持 |
| 更早的提交/分支 | 不保证 |

## 部署方必须自查的默认值

仓库为了开箱可用保留了一些**仅适合本地试用**的默认值，生产部署前必须改：

| 项 | 默认值 | 要求 |
| --- | --- | --- |
| 超管账号 | `superadmin` / `admin123456` | 首次登录立即改密码 |
| `MYSQL_ROOT_PASSWORD` | 无（compose 强制要求） | 强随机密码 |
| `REDIS_PASSWORD` | `zd_redis_2026` | 改成强随机值，或让 Redis 仅监听容器网络 |
| Milvus 内置 MinIO | `minioadmin` / `minioadmin`，且 9000/9001 映射到宿主机 | 改凭据，或把端口绑定到 `127.0.0.1` / 不对外暴露 |
| `config.ini` 中的 `[llm] api_key`、`[mineru] api_token`、`[sms]`、`[alipay]`、`[qcc]` | 空 | 只从密钥管理系统或部署环境注入 |
| `[app] file_proxy_signing_key` / `SECRET_KEY` | 自动生成 | 多实例部署必须显式配置为同一值，且上线后不可更换 |

## 明令禁止的反模式

- 把 `backend/conf/config.ini` 或根目录 `.env` 提交到任何仓库（包括私有仓库）——
  它们一旦进入 git 历史就会永久留存。仓库已通过 `.gitignore` 排除，请勿用 `git add -f` 绕过。
- 在前端代码里硬编码任何密钥（浏览器可见即等同公开）。
- 关闭 `[app] environment=production` 或把 `[app] debug` 设为 `true` 后对外提供服务，
  错误页会泄露堆栈与配置。
- 将支付回调地址指向不可公网访问的地址，或忽略回调验签。

## 已知的设计取舍

- 「写作暂停」注册表在进程内，因此默认单 worker（`UVICORN_WORKERS=1`）；调大 worker 数会让
  暂停功能在部分请求上失效，这属于已知限制，不是漏洞。
- 标书正文与上传文件通过签名 URL 访问（`/api/system/file/{id}/proxy/?sig=...`），
  密钥上线后不可更换，否则存量正文里的图片会全部 403。
