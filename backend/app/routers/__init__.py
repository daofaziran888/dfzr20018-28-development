"""业务路由汇总：专用场景路由先注册，通用资源路由兜底按模块 key 分派。"""
from app.routers import claim, resource

ROUTERS = [claim, resource]
