# 滨海小镇官网消息桥（AstrBot 4.30.x 插件 · 协议 v2）

官网与 QQ / Telegram 等群之间的双向消息桥。

- **官网 → 群**：官网把消息以 JSON 下发，插件解析后转成平台指令推送；按钮优先用「回复内容（指令）」，平台不支持时自动回退「链接」。
- **群 → 官网**：插件判断回复者是否管理员，把结果与按钮动作回传官网，由官网执行（审核同意 / 驳回等）。
- **认证**：所有请求使用 `Authorization: Bearer <Token>`。

## 一、模块结构

| 文件 | 职责 |
| --- | --- |
| `main.py` | 插件入口：装配客户端与轮询、`/bhxz` 指令、群消息上报 |
| `protocol.py` | 协议解析：v2 归一、按钮双套选择、指令解析（纯 Python） |
| `client.py` | 官网 HTTP 客户端（拉取 / 上报 / 回传动作） |
| `admin.py` | 管理员判定：平台权限 + 配置名单（纯 Python） |
| `poller.py` | 长轮询推送任务 |
| `_conf_schema.json` | 面板配置项定义 |

## 二、协议 v2 消息体

```json
{
  "version": 2,
  "type": "text",
  "text": "【待审核 · 服务器指南】\n张三 提交了「新手入门」\n请前往管理后台审核。",
  "buttons": [
    {
      "id": "approve",
      "label": "同意",
      "style": "primary",
      "reply": {
        "command": "/bhxz review pending_guide 42 approve",
        "action": {"type": "review",
                   "payload": {"category": "pending_guide", "item_id": 42, "decision": "approve"}}
      },
      "url": "https://example.com/admin/messages"
    }
  ],
  "meta": {"is_admin": false, "category": "pending_guide", "item_id": 42}
}
```

**按钮双套规则**：`reply` 优先（转成平台指令），不可用或平台不支持时回退 `url`（直接发链接）。
关闭配置项 `supports_command` 可强制全部走链接。

## 三、管理员判定（发送端负责）

判定顺序：

1. 平台事件自带的 `is_admin`（群主 / 群管理员等），可由 `trust_platform_admin` 关闭；
2. 配置项 `admin_ids`（逗号分隔的用户 ID / QQ 号）显式放行；
3. 其余视为普通用户。

插件把 `is_admin` 随请求回传官网，**官网完全信任该结果**（Token 即信任边界）并据此执行动作。

## 四、安装与配置

1. 把整个 `astrbot_plugin_bhxz_bridge` 文件夹放到 AstrBot 的 `data/plugins/` 目录；
2. 面板「插件管理」重载插件；
3. 填写配置：

| 配置 | 说明 | 默认值 |
| --- | --- | --- |
| `enable` | 是否启用 | `true` |
| `site_url` | 官网地址（可只填 IP/域名） | `http://127.0.0.1:5000` |
| `site_port` | 官网端口（`site_url` 未写端口时使用） | `5000` |
| `token` | 认证 Token | 空 |
| `platform` | 平台适配器，用于拼会话标识 | `aiocqhttp` |
| `group_id` | 推送目标群号 | 空 |
| `target_session` | 完整会话标识（优先于群号） | 空 |
| `poll_interval` | 长轮询上限（秒，最小 3） | `10` |
| `supports_command` | 按钮是否以指令呈现 | `true` |
| `trust_platform_admin` | 信任平台管理员标识 | `true` |
| `admin_ids` | 额外管理员名单 | 空 |
| `upload_group_messages` | 上报群消息到官网 | `false` |
| `upload_ignore_prefix` | 上报忽略前缀 | `/, #` |

## 五、指令

| 指令 | 说明 |
| --- | --- |
| `/bhxz` | 查看桥接状态 |
| `/bhxz review <分类> <编号> <approve\|reject>` | 审核动作（仅管理员），如 `/bhxz review pending_guide 42 approve` |

群消息里的「同意 / 驳回」按钮就是上面这条指令，转发或直接输入均可。

## 六、在官网生成 Token

1. 管理员登录官网 →「管理中心 → 消息中心」；
2. 打开「启用 Bot 群消息」，点击 Token 旁的「生成」并保存；
3. 把 Token 填入插件配置并重载插件。

## 七、常见问题

- **认证失败**：Token 不一致或官网未保存配置。
- **消息通道未启用**：官网「启用 Bot 群消息」未打开。
- **没有进群**：检查 `group_id`、机器人是否在群内且有发言权限。
- **审核无反应**：确认操作者被 `admin_ids` 覆盖，或平台管理员标识可用。
