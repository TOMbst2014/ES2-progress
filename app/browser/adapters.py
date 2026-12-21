"""DOM adapters are candidates, not a promise about third-party page versions."""
from urllib.parse import urlsplit, urlunsplit

PRESETS = []
INPUTS = ['textarea#chat-input', 'textarea[data-testid="chat_input_input"]', 'textarea[placeholder]', '[contenteditable="true"][role="textbox"]', 'textarea', '[contenteditable="true"]']
SENDS = ['button[data-testid="chat_input_send_button"]', '[data-testid="chat_input_send_button"]', 'button[aria-label="发送"]', 'button[aria-label="Send"]', '[role="button"][aria-label="发送"]', 'button[data-testid="send-button"]', 'button:has-text("发送")', 'button:has-text("Send")']
ANSWERS = ['[data-message-author-role="assistant"]', '[data-role="assistant"]', '[data-testid="assistant-message"]', '[data-testid="receive_message"]', '[data-testid="message_text_content"]', '.ds-markdown', '.markdown-body']
NEW_CHATS = ['button:has-text("开启新对话")', 'button:has-text("新对话")', 'button:has-text("新建对话")', '[role="button"]:has-text("开启新对话")', '[data-testid="create_conversation_button"]', 'button[aria-label="New chat"]', 'a:has-text("New chat")']
BUSY = ['button[aria-label="停止生成"]', 'button[aria-label="停止回答"]', 'button[aria-label="Stop generating"]', 'button[data-testid="stop-button"]', '[data-testid="chat_input_stop_button"]', 'button:has-text("停止生成")']


def validate_url(url, allow_local=False):
    if not isinstance(url, str) or len(url) > 2000:
        raise ValueError('请输入有效的聊天网页地址')
    parsed = urlsplit(url.strip())
    if parsed.username or parsed.password or not parsed.hostname:
        raise ValueError('网页地址不能包含账号或密码')
    if parsed.scheme != 'https':
        if not (allow_local and parsed.scheme == 'http' and parsed.hostname in ('localhost','127.0.0.1')):
            raise ValueError('请填写 https:// 开头的聊天网页地址')
    return urlunsplit((parsed.scheme,parsed.netloc,parsed.path or '/', '', ''))


def origin(url):
    p = urlsplit(url)
    return (p.scheme.lower(), p.hostname, p.port)


def preset_for(url):
    return {'id':'auto','name':urlsplit(url).hostname or '网页模型','url':url}


def parse_reply(content, request_id):
    """Ignore stale replies and partial JSON; never scrape the entire conversation."""
    import json
    decoder = json.JSONDecoder()
    for start, char in enumerate(content[:160000]):
        if char != '{': continue
        try:
            obj, end = decoder.raw_decode(content[start:])
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict) and obj.get('verity_request_id') == request_id and isinstance(obj.get('result'), dict):
            return obj['result']
    return None
