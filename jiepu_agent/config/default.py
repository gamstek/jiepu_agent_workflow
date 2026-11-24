import os

base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.siliconflow.cn/v1")
# 仅从环境变量读取，勿在此写明文 key（会随 git 提交泄露）
api_key = os.environ.get("DEEPSEEK_API_KEY", "")
model = "deepseek-ai/DeepSeek-V4.1-Flash"
