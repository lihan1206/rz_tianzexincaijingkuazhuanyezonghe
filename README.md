# 天择新财经跨专业综合实训平台

## 技术栈
- 前端：Vue 3 + Vite + Element Plus + ECharts
- 后端：FastAPI + SQLAlchemy + Pydantic
- 数据库：MySQL 8.0
- 部署：Docker + Docker Compose + Nginx

## 启动指南
1. 确保已安装并启动 Docker Desktop。
2. 在项目根目录执行：
   ```bash
   docker compose up --build
   ```
3. 等待数据库、后端、前端全部启动完成后访问：
- 前端：http://localhost:3000
- 后端接口：http://localhost:8000
- 接口文档：http://localhost:8000/docs
- 数据库：localhost:3307（用户名：root，密码：root）

## 默认账号
- 管理员：`admin / 123456`
- 教师：`teacher01 / 123456`
- 学生：`student01 / 123456`

## 主要功能
- 角色登录与权限控制
- 实训项目管理
- 任务创建、编辑、删除、提交
- 提交评分与成绩反馈
- 智能推荐
- 数据看板与图表
- 成绩报告 PDF 导出
- 删除确认弹窗与网络错误提示

## 说明
- 所有业务数据都来自 MySQL 数据库。
- 启动时会自动完成建表与演示数据初始化，保证页面打开后可直接看到内容。
- 前后端都已容器化，支持 `docker compose up --build` 一键启动。
