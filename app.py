import streamlit as st
import openai
import os

# ---- Page config ----
st.set_page_config(page_title="Customer Care", page_icon="💬")
st.title("💬 Our Support Chat")

# ---- Get API key (we'll set this later) ----
openai.api_key = os.environ.get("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")
# ---- System prompt – EDIT THIS WITH YOUR OWN INFO ----
SYSTEM_PROMPT = """
You are a helpful customer support agent for "Acme Corp".
Use the information below to answer questions. Always be polite.
If you don't know the answer, say: "I'm sorry, I don't have that information. Please email help@acme.com."

Company info:
- Return policy: 30 days free return. Item must be unused.
- Shipping: Free on orders over $50. Arrives in 3-5 business days.
- Contact: support@acme.com, phone (555) 123-4567
"""

# ---- Chat history ----
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]

# ---- Show old messages ----
for message in st.session_state.messages:
    if message["role"] != "system":
        with st.chat_message(message["role"]):
            st.write(message["content"])

# ---- Chat input ----
user_input = st.chat_input("Type your question here...")

if user_input:
    # Show user message
    st.chat_message("user").write(user_input)
    st.session_state.messages.append({"role": "user", "content": user_input})
    
    # Get AI answer
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            response = openai.chat.completions.create(
                model="gpt-4o-mini",   # cheap and fast
                messages=st.session_state.messages,
                temperature=0.3,
            )
            reply = response.choices[0].message.content
        st.write(reply)
    st.session_state.messages.append({"role": "assistant", "content": reply})
