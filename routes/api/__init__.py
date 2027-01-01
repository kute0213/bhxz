"""API 路由：公开 API、验证码、邮箱验证码、Bot 消息通道。"""

from routes.api.public import api_bp
from routes.api.captcha import captcha_bp
from routes.api.email_code import email_code_bp
from routes.api.bot_message import bot_message_bp

__all__ = ['api_bp', 'captcha_bp', 'email_code_bp', 'bot_message_bp']