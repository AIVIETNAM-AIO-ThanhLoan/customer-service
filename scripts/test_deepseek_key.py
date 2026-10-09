import os
from dotenv import load_dotenv
from openai import OpenAI

# Nạp biến môi trường từ file .env
load_dotenv()

# Khởi tạo OpenAI Client kết nối tới DeepSeek API
client = OpenAI(
    api_key=os.getenv("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com"
)

# Gọi API theo cấu hình trong ảnh
response = client.chat.completions.create(
    model="deepseek-flash",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Hello!"},
    ],
    extra_body={
        "thinking": {"type": "enabled"},
        "reasoning_effort": "high",
    },
    stream=False,
)

# In kết quả phản hồi
print(response.choices[0].message.content)