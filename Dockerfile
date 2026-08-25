# 第一段：准备 Python 基础运行环境

# 以已经装好 Python 3.12 的精简 Linux 环境作为镜像地基
FROM python:3.12-slim

# 不在容器里生成 .pyc 缓存
ENV PYTHONDONTWRITEBYTECODE=1
# Python 日志立即输出，便于观察容器日志
ENV PYTHONUNBUFFERED=1

# 把容器内 /app 设为后续构建和运行的默认目录，类似持续生效的 cd /app，与 Mac 上的仓库路径无关
WORKDIR /app


# 第二段：复制依赖清单并在构建镜像时安装依赖

# 把仓库里的 requirements-runtime.txt 放到镜像的 /app/requirements-runtime.txt
COPY requirements-runtime.txt .
# 在构建镜像时安装依赖，不是每次启动容器时安装，--no-cache-dir 不在最终镜像里保留 pip 下载缓存
RUN python -m pip install --no-cache-dir -r requirements-runtime.txt


# 第三段：创建低权限运行用户并复制正式应用代码

# 在镜像内创建 app_group 用户组，再创建属于该组的 app_user 系统用户，不创建个人主目录。
# \：表示一条 Dockerfile 指令换行继续。&&：只有创建用户组成功，才继续创建用户
RUN groupadd --system app_group \
    && useradd --system --gid app_group --no-create-home app_user

# 把仓库的 app/ 目录复制到容器 WORKDIR 下的 app/ 目录，并将复制内容的所有者设置为 app_user:app_group
COPY --chown=app_user:app_group app ./app

# 此后容器默认以 app_user 身份运行
USER app_user


# 第四段：声明容器端口并设置默认启动命令

# 声明应用预期监听容器内 8000 端口，但不会自动开放到 Mac
EXPOSE 8000

# python -m uvicorn：使用镜像当前 Python 环境启动 Uvicorn
# app.main:app：/app/app Python 包的 main.py 模块中创建的 FastAPI 对象
# --host 0.0.0.0：监听容器所有网络接口，使 Mac 的端口映射可以访问
# --port 8000：Uvicorn 在容器内监听 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
