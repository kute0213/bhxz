"""协议常量：版本号与所有枚举取值。

单独成文件，避免发送端（AstrBot 插件）或其他调用方为了拿一个常量而
把整个消息模块（含 Flask / DuckDB 依赖）导入进来。
"""

# 协议版本：结构不兼容变更时 +1，读取端必须能升级旧版本（见 message.normalize）
VERSION = 2

# 消息正文格式
MESSAGE_TYPES = ('text', 'markdown', 'card')
# 按钮视觉意图
BUTTON_STYLES = ('primary', 'secondary', 'danger')
# 按钮回退优先级：reply（回复内容 / 平台指令）优先，url（链接）次之
BUTTON_MODES = ('reply', 'url', 'none')
# v1 遗留的按钮动作写法，读取时自动升级
LEGACY_BUTTON_ACTIONS = ('url', 'command')

DEFAULT_BUTTON_STYLE = 'secondary'
DEFAULT_MESSAGE_TYPE = 'text'

# 动作类型（发送端回传、官网执行）
ACTION_REVIEW = 'review'
