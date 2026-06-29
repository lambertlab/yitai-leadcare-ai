from fastapi import FastAPI

# 创建一个 Web 应用对象
app = FastAPI()

# 声明一个 GET 接口，路径是 /health
@app.get("/health")
def health_check():
    # “"status": "ok"” 是一个 dict，用{}包装起来后，FastAPI 会自动将其转成 JSON 响应
    return {"status": "ok"}
