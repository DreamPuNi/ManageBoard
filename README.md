# ManageBoard

ManageBoard 是一个面向个人 VPS 的轻量管理面板，风格偏粉色动漫形象页，但功能边界按公网管理后台来设计。

它适合放在自己的服务器上，用来查看主机状态、管理白名单 systemd 服务、整理 Markdown 笔记，以及存放轻量文件。

## 功能

- 首页：CPU、内存、磁盘、网络、运行时间、服务健康度。
- 功能：白名单 systemd 服务状态、启动、停止、重启、日志查看。
- 服务配置：支持外部配置入口，也支持面板内保存白名单配置字段。
- 笔记：Markdown 新建、上传、编辑、按文件夹组织。
- 云存储：轻量文件上传、按文件夹组织、下载。
- 安全：登录、Session、CSRF、路径穿越防护、禁止任意命令执行。

## 技术栈

- Python
- FastAPI
- Jinja2
- HTMX
- psutil
- systemd / journalctl

## 本地运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python -m scripts.make_password_hash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000
```

开发环境默认账号密码是：

```text
admin / admin
```

生产环境必须修改。

## VPS 部署

推荐让服务器上的 Claude Code 直接阅读并执行：

[docs/CLAUDE_CODE_DEPLOY.md](docs/CLAUDE_CODE_DEPLOY.md)

核心流程：

1. `git clone` 本仓库。
2. 创建 Python 虚拟环境并安装依赖。
3. 复制 `.env.example` 为 `.env`，填写登录密码 hash 和 secret。
4. 按需修改 `config/services.yml`。
5. 复制 `deploy/manageboard.service` 到 systemd。
6. 复制 `deploy/nginx.conf` 到 Nginx。
7. 配置 HTTPS。
8. 只给面板用户最小 sudoers 权限。

## 数据目录

运行时数据不进 Git：

```text
var/notes                 Markdown 笔记
var/storage               轻量文件
var/service-settings.yml  服务配置字段
```

## 安全边界

这个项目不是“网页终端”，也不应该变成网页终端。

- 不执行任意 shell 命令。
- 不提供任意文件编辑。
- systemd 服务必须写进 `config/services.yml` 白名单。
- 服务配置字段必须写进 `config/services.yml` 白名单。
- 文件上传只能进入 `var/notes` 或 `var/storage`。
- 公网部署必须使用 HTTPS 和强密码。

如果你要在公网暴露它，别偷懒。公网控制台最大的风险不是页面难看，而是权限边界失守。
