# Claude Code 部署指南

这份文档给服务器上的 Claude Code 使用。目标是：只拉取仓库、填写配置、关联 systemd/Nginx，不在服务器上改业务代码。

## 0. 前提

服务器假设为 Ubuntu/Debian。

需要：

```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-pip nginx
```

如果要配置 HTTPS，还需要：

```bash
sudo apt install -y certbot python3-certbot-nginx
```

## 1. 拉取项目

```bash
cd /opt
sudo git clone https://github.com/DreamPuNi/ManageBoard.git
sudo chown -R $USER:$USER /opt/ManageBoard
cd /opt/ManageBoard
```

如果仓库地址不同，以 GitHub 实际地址为准。

## 2. 创建 Python 环境

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

不要在服务器上改 Python 代码。

## 2.1 创建运行用户

ManageBoard 不应该用 root 跑。

```bash
sudo useradd --system --home /opt/ManageBoard --shell /usr/sbin/nologin manageboard || true
```

## 3. 生成登录密码

```bash
.venv/bin/python -m scripts.make_password_hash
```

复制输出的 hash。

## 4. 创建 `.env`

```bash
cp .env.example .env
nano .env
```

必须修改：

```env
MANAGEBOARD_USERNAME=admin
MANAGEBOARD_PASSWORD_HASH=这里填刚才生成的hash
MANAGEBOARD_SECRET_KEY=这里填一串足够长的随机字符串
MANAGEBOARD_SESSION_MAX_AGE=86400
MANAGEBOARD_ENV=production
```

生成 secret 示例：

```bash
python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
```

## 5. 配置服务清单

编辑：

```bash
nano config/services.yml
```

只改配置，不改代码。

每个服务至少需要：

```yaml
- id: sillytavern
  name: SillyTavern
  description: 角色聊天与前端交互服务
  category: AI
  systemd_unit: sillytavern.service
  enabled_actions: [start, stop, restart]
  log_lines: 120
  config_url: http://127.0.0.1:8001
```

### 外部配置界面

像 SillyTavern 这种自带 Web UI 的服务，只需要填：

```yaml
config_url: http://127.0.0.1:8001
```

面板会提供跳转入口。

### 面板内配置字段

像 Claude Code API Key 这种字段，用白名单：

```yaml
config_fields:
  - name: ANTHROPIC_API_KEY
    label: Claude API Key
    type: password
    placeholder: sk-ant-...
    help: 留空保存时会保留原值。
```

保存后会写入：

```text
var/service-settings.yml
```

注意：保存到面板不等于服务自动读取。要让服务读取这些值，需要你的 systemd unit 或启动脚本主动加载该文件，或者你后续写一个同步脚本。首版先不自动改系统服务，避免误伤。

## 6. 确保被管理服务是 systemd unit

ManageBoard 只控制 systemd 白名单服务。

检查：

```bash
systemctl status sillytavern.service
systemctl status claude-code.service
systemctl status zerotier-one.service
```

如果服务不存在，先为对应工具创建 systemd unit。模板在：

```text
deploy/examples/
```

## 7. 安装 ManageBoard systemd 服务

先把项目目录交给运行用户：

```bash
sudo chown -R manageboard:manageboard /opt/ManageBoard
```

复制模板：

```bash
sudo cp deploy/manageboard.service /etc/systemd/system/manageboard.service
sudo systemctl daemon-reload
sudo systemctl enable --now manageboard.service
```

检查：

```bash
systemctl status manageboard.service
journalctl -u manageboard.service -n 100 --no-pager
```

应用只应该监听本机：

```text
127.0.0.1:8000
```

不要直接把 uvicorn 暴露到公网。

## 8. 配置 Nginx

复制模板：

```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/manageboard
sudo ln -s /etc/nginx/sites-available/manageboard /etc/nginx/sites-enabled/manageboard
sudo nginx -t
sudo systemctl reload nginx
```

编辑模板里的域名：

```nginx
server_name your-domain.example;
```

## 9. 配置 HTTPS

```bash
sudo certbot --nginx -d your-domain.example
```

## 10. 最小 sudoers

ManageBoard 需要控制白名单服务时，才需要 sudoers。

先确认系统命令路径：

```bash
which systemctl
which journalctl
```

Ubuntu/Debian 通常是 `/usr/bin/systemctl` 和 `/usr/bin/journalctl`。如果你的服务器不同，按实际路径改 `deploy/sudoers.example`。

复制示例前先读懂：

```bash
cat deploy/sudoers.example
```

然后手工创建：

```bash
sudo visudo -f /etc/sudoers.d/manageboard
```

原则：

- 只允许 `systemctl start/stop/restart/is-active/is-enabled` 指定服务。
- 只允许 `journalctl -u` 指定服务。
- 不给完整 sudo。

## 11. 访问

```text
https://your-domain.example
```

如果还没配域名，可以先用 SSH 隧道：

```bash
ssh -L 8000:127.0.0.1:8000 user@your-vps-ip
```

然后本地打开：

```text
http://127.0.0.1:8000
```

## 12. 服务器侧禁止事项

Claude Code 在服务器上不要做这些事：

- 不要改 `app/`、`templates/`、`static/` 里的业务代码。
- 不要把 API Key 写进 Git。
- 不要把 `var/` 提交。
- 不要开放 uvicorn 端口到公网。
- 不要给 ManageBoard 用户完整 sudo。

需要变更功能时，在本地仓库改代码、测试、提交，再让服务器 `git pull`。
