# 哆啦A梦桌面悬浮窗客户端 (Electron)

基于 **Electron** 构建的 Windows 透明无边框桌面悬浮窗桌宠外壳（Issue `#5`）。

## 特性
- **透明无边框、置顶、自由拖拽、空白处点击穿透**
- 自动启动并托管本地 FastAPI 后端（也可通过 `DORAEMON_BACKEND_URL` 连接远程大脑）
- **系统托盘菜单**：显示/隐藏、打开完整控制台、一键喂铜锣烧、置顶切换、退出
- **全局快捷键**：`Ctrl + Shift + D` 一键唤起

## 安装与启动

```powershell
cd desktop
npm install
npm start
```

或直接在仓库根目录运行：

```powershell
.\start-desktop.ps1
```

## 连接远程后端（多端共享同一个大脑）

```powershell
$env:DORAEMON_BACKEND_URL="http://你的主机IP:8765"
npm start
```

## 打包 Windows 可执行程序（NSIS / 便携版）

```powershell
cd desktop
npm run build:win
```

打包产物位于 `desktop/dist/`。
