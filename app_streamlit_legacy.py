import streamlit as st
import re
import base64
from query import get_rag_chain
from config import IMAGES_DIR

# 旧版 Streamlit 前端，保留作对照：streamlit run app_streamlit_legacy.py

# ================= 1. 注入 CSS 美化图片排版 =================
st.markdown("""
<style>
    div[data-testid="stChatMessage"] img {
        display: block !important;      /* 强制块级元素，独占一行 */
        margin: 15px auto !important;   /* 上下留白，左右居中 */
        max-width: 90% !important;      /* 防止超大图撑爆屏幕 */
        height: auto !important;
        border-radius: 10px !important; /* 圆角 */
        box-shadow: 0 4px 8px rgba(0,0,0,0.1) !important; /* 柔和阴影 */
    }
</style>
""", unsafe_allow_html=True)

# ================= 2. 图片路径转 Base64 工具函数 =================
def replace_img_with_base64(match):
    alt_text = match.group(1)
    img_path_str = match.group(2)
    img_name = img_path_str.split("/")[-1]
    img_path = IMAGES_DIR / img_name

    if img_path.exists():
        ext = img_path.suffix.replace(".", "")
        if ext == "jpg": ext = "jpeg"
        b64 = base64.b64encode(img_path.read_bytes()).decode("utf-8")
        return f"![{alt_text}](data:image/{ext};base64,{b64})"
    return f"*(图片缺失: {img_name})*"

IMG_PATTERN = r'!\[(.*?)\]\((images/.*?)\)'

# ================= 3. 页面初始化 =================
st.set_page_config(page_title="本地 RAG 知识库", page_icon="📚", layout="wide")
st.title("📚 本地多模态 RAG 知识库")

if "messages" not in st.session_state:
    st.session_state.messages = []

# 渲染历史消息
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        display_text = re.sub(IMG_PATTERN, replace_img_with_base64, msg["content"])
        st.markdown(display_text, unsafe_allow_html=True)

# ================= 4. 用户交互 =================
if prompt := st.chat_input("请输入你的问题..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        rag_chain = get_rag_chain()
        message_placeholder = st.empty()
        raw_buffer = ""

        # 流式打字过程
        for chunk in rag_chain.stream(prompt):
            raw_buffer += chunk
            # 打字时遇到图片语法，先显示一个小提示，防乱码
            typing_text = re.sub(IMG_PATTERN, '**[⏳ 图片加载中...]**', raw_buffer)
            message_placeholder.markdown(typing_text + "▌")

        # 流式结束，瞬间替换成真实图片并应用 CSS
        final_text = re.sub(IMG_PATTERN, replace_img_with_base64, raw_buffer)
        message_placeholder.markdown(final_text, unsafe_allow_html=True)

        st.session_state.messages.append({"role": "assistant", "content": raw_buffer})
