# 关于平台运行所有模型部署教程
## 1. QWen3-32b-AWQ模型部署（Ubuntu22.04）
### 简单调试
    创建运行基础环境，建议python3.10
            pip install modelscope
    安装vllm运行依赖：pip install vllm
    配置模型拉取镜像：VLLM_USE_MODELSCOPE=true
    当前显卡为4090 24GB显存配置，显卡配置更高的可以尝试拉取更大尺寸模型且配置更高的上下文长度 模型 vllm serve Qwen/Qwen3-14B-AWQ -- max-model-len 67800
### 加入系统启动
    1.创建自启动配置文件：sudo vi /etc/systemd/system/vllm.service
    2. 添加内容：
        [Unit]
        Description=vLLM Server for Qwen/Qwen3-14B-AWQ
        After=network.target
        
        [Service]
        # 请修改为你要运行此服务的用户名，确保该用户有相关目录和环境的权限
        User=<your-user>
        # 请修改为你的 Conda 初始化脚本 conda.sh 的实际路径
        Environment="PATH=/home/<your-user>/miniconda3/envs/vllm/bin:/usr/local/bin:/usr/bin:/bin"
        # 设置环境变量 VLLM_USE_MODELSCOPE
        Environment=VLLM_USE_MODELSCOPE=true
        # 设置工作目录，可改为模型所在目录或其他合适路径
        WorkingDirectory=/home/<your-user>
        
        # 启动命令，核心是激活 conda 环境并启动 vllm serve
        ExecStart=/bin/bash -c '\
            source /home/<your-user>/miniconda3/etc/profile.d/conda.sh && \
            conda activate vllm && \
            exec vllm serve Qwen/Qwen3-14B-AWQ --max-model-len 67800'
        
        # 服务失败时自动重启
        Restart=on-failure
        # 重启等待时间
        RestartSec=5
        # 标准输出和错误输出到 syslog，便于使用 journalctl 查看
        StandardOutput=syslog
        StandardError=syslog

### 3.重启服务
    # 重新加载 systemd 配置
    sudo systemctl daemon-reload
    # 启动 vllm 服务
    sudo systemctl start vllm.service
    # 设置开机自动启动 (可选但推荐)
    sudo systemctl enable vllm.service
    # 查看服务运行状态
    sudo systemctl status vllm.service

    # 实时查看服务日志（按 Ctrl+C 退出）
    sudo journalctl -u vllm-30b.service -f
    # 查看该服务的全部日志
    sudo journalctl -u vllm.service
    # 查看本次启动以来的日志
    sudo journalctl -u vllm.service -b
    # 查看指定时间段的日志
    sudo journalctl -u vllm.service --since "2024-01-01 00:00:00" --until "2024-01-01 12:00:00"


## Qwen3-30b模型



## Qwen3-vl-8b模型
```commandline
# 重新加载 systemd 配置
sudo systemctl daemon-reload
# 启动 vllm 服务
sudo systemctl start vllm-vl-8b.service
# 设置开机自动启动 (可选但推荐)
sudo systemctl enable vllm-vl-8b.service
# 查看服务运行状态
sudo systemctl status vllm-vl-8b.service

# 实时查看服务日志（按 Ctrl+C 退出）
sudo journalctl -u vllm-vl-8b.service -f
# 查看该服务的全部日志
sudo journalctl -u vllm-vl-8b.service
# 查看本次启动以来的日志
sudo journalctl -u vllm-vl-8b.service -b
# 查看指定时间段的日志
sudo journalctl -u vllm-vl-8b.service --since "2024-01-01 00:00:00" --until "2024-01-01 12:00:00"
```

# Mineru模型启动
conda activate miner_u
export CUDA_VISIBLE_DEVICES=1
export MINERU_MODEL_SOURCE=modelscope
mineru-vllm-server --port 48002 --gpu-memory-utilization 0.3

nohup mineru-vllm-server --port 48002 --gpu-memory-utilization 0.3 &


nohup python manage.py runserver 0.0.0.0:8000 > server.log 2>&1 &


