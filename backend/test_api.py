import os
from openai import OpenAI

from dotenv import load_dotenv
load_dotenv(override=True)

### API-KEY测试
# client = OpenAI(
#     api_key=os.getenv("DASHSCOPE_API_KEY"),
#     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
# )
#
# completion = client.chat.completions.create(
#     # 模型列表：https://help.aliyun.com/zh/model-studio/getting-started/models
#     model="qwen-plus",
#     messages=[
#         {"role": "system", "content": "You are a helpful assistant."},
#         {"role": "user", "content": "你是谁？"},
#     ],
# )
# print(completion.model_dump_json())



### 官方库测试--》测试qwen3-vl

from langchain_community.chat_models.tongyi import ChatTongyi

model = ChatTongyi(
    model="qwen3-vl-plus",
)

question = "你好，你是多模态大模型吗？"

result = model.invoke(question)
print(result.content)