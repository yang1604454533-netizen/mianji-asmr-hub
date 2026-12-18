# 眠集 · ASMR 聚合浏览器

![界面预览](assets/preview.png)

把十五个 ASMR 站点的作品与作者收进同一个本地书架，并为更多平台提供关键词搜索直达。程序是一个独立的桌面窗口（WebView2），不依赖浏览器标签页；筛选、搜索都在本机完成，点击卡片会用默认浏览器打开原站。

> [!NOTE]
> 本仓库收录的是标题、封面地址、分类、时长和跳转链接等元数据索引，不下载或转存音视频。所有内容版权归原站点与作者所有。

## 快速开始

1. 下载 Release 中的 `眠集ASMR浏览器-v1.4.0.exe`（或从源码打包）。
2. 双击运行，首次启动会花几秒把内置索引复制到 `%LOCALAPPDATA%\AsmrHub`。
3. 左侧选择筛选项，顶部输入关键词，点击卡片打开原站。
4. 侧栏「站外搜索」可一键跳转到抖音、小红书、知乎、贴吧、Google 搜索页。

### 从源码运行

```powershell
python -m pip install -r requirements.txt
python run.py
```

只启动后端调试：

```powershell
python tools/dev_server.py   # http://127.0.0.1:8791/
```

重新抓取全部索引：

```powershell
python -m asmr_hub.crawl --db data/seed.db --full
```

### 打包 exe

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

产物为 `dist\MianJi-ASMR.exe`，脚本还会复制一份到桌面。

## 功能

- **统一卡片墙**：封面、时长、作者、日期、来源一目了然。
- **多维筛选**：来源 / 内容主题 / 角色 / 剧情场景 / 道具触发物 / 语言 / 内容形式 / 地区 / 平台 / 获取方式 / 时长。
- **细粒度标签**：
  - 角色：女仆、护士、姐姐、空乘、魅魔、巫女、吸血鬼……
  - 剧情场景：掏耳店、美容院、诊所、飞机、酒店、浴室、审讯……
  - 道具：棉签、鹅毛棒、耳勺、梳子、麦克风/3Dio、史莱姆、水、精油/乳液……
- **关键词搜索**：标题、作者、标签、简介，支持中文模糊匹配。
- **三个视图**：全部内容 / 作品 / 作者，加上本地收藏。
- **排序**：智能排序、最新、最早、标题、随机漫游。
- **随便听听**：按当前筛选随机挑一条并打开原站。
- **隐私模式**：一键模糊所有封面，适合公共场合。
- **深色 / 浅色主题**：自动记住偏好。
- **键盘快捷键**：`Ctrl+K` 搜索，`/` 聚焦搜索，`Esc` 关闭侧栏或清空搜索。
- **站外搜索**：B站、抖音、Google、贴吧、知乎、小红书的一键直达。
- **启动自动检测**：每次打开程序都会在后台检测十五个站点是否有新内容——先做轻量比对（各站最新一条/第一页），只有出现新条目的站点才增量抓取；检测期间界面可正常使用，左下角会显示检测状态，完成后列表自动刷新。侧栏「更新内容」可手动再触发一次同样检测。

## 收录来源

当前展示 **61,539 条**（59,348 条作品 + 2,191 位作者）：

| 站点 | 数量 | 内容 | 地址 |
| --- | ---: | --- | --- |
| ASMR大全 | 1,358 | 作者目录、平台与风格标签 | https://asmrdq.com/ |
| ASMR第一站 | 833 | 作者目录、平台与风格标签 | https://asmr1.com/ |
| 助眠啦 | 1,965 | 音频 / 视频作品 | https://asmrla.com/ |
| 番茄助眠 | 1,425 | 视频作品、15 类触发音 | https://miasmr.com/zh |
| 中文ASMR | 6,071 | 视频作品、会员/免费分类 | https://www.asmrzm2.com/yzrl/zwasmr/ |
| 哔哩哔哩 | 4,922 | ASMR 搜索视频、UP主、封面、时长 | https://search.bilibili.com/all?keyword=ASMR |
| YouTube | 616 | ASMR 搜索视频、频道、封面、时长 | https://www.youtube.com/results?search_query=ASMR |
| Sleep Island | 338 | ASMR / 助眠播客音频 | https://www.sleepisland.org/en/podcasts/show-8882a38b0328 |
| ASMR Online | 234 | 精选 YouTube ASMR 视频目录 | https://asmronline.net/ |
| 音声圈 | 4,485 | 中文音声、ASMR 主播作品、免费/会员分类 | https://www.asmr521.com/ |
| ASMR吧 | 184 | 国内 / 国外 / 韩国 / 女性向 ASMR 视频 | https://www.ufov8.com/ |
| ASMR第一 | 17,947 | 中国 / 韩国 / 日本 / 欧美 ASMR 视频 | https://www.asmrsp.com/ |
| ASMR.one | 14,000 | 日语同人音声、声优、中文标签、时长 | https://asmr.one/ |
| Niconico | 7,000 | 标题含 ASMR 的最新视频、标签与时长 | https://www.nicovideo.jp/search/ASMR |
| Apple 播客 | 161 | ASMR / 助眠播客节目与封面 | https://podcasts.apple.com/ |

其中李允儿er 相关内容单独收录了 **297 条**（含 B站 295 条），不会被成人向过滤误伤。

### 各平台是如何收录的

- **ASMR大全 / ASMR第一站**：作者目录页 + WordPress API 补字段。
- **助眠啦 / 中文ASMR**：WordPress API 批量抓取标题、封面、分类和标签。
- **番茄助眠**：15 个触发音分类主页 + 公开 JSON 接口。
- **哔哩哔哩**：B站搜索接口，多关键词分页抓取，并按频道补充李允儿er的 293 条视频。
- **YouTube**：搜索结果页内的公开数据。
- **Sleep Island**：播客列表页，包含可直接播放的音频与封面。
- **ASMR Online**：精选视频目录页，跳转到 YouTube 原视频。
- **音声圈 / ASMR吧**：WordPress API 批量抓取标题、封面、分类与简介。
- **ASMR第一**：分类列表页（中国 / 韩国 / 日本 / 欧美），按卡片抓取标题、作者、时长、封面与相对日期。
- **ASMR.one**：公开作品接口，抓取最新 14,000 条同人音声的标题、社团、声优、中文标签、时长与发售日期。
- **Niconico**：快照搜索 API，抓取标题含 ASMR 的最新 7,000 条视频。
- **Apple 播客**：iTunes 搜索接口，抓取 ASMR / 助眠相关播客节目。
- **Telegram / 抖音 / 小红书 / 知乎 / 贴吧**：作为发现渠道检索新站点；这些平台本身受登录、反爬或频道预览限制，未直接入库。
- **抖音 / 小红书 / 知乎 / 贴吧 / Google**：受登录或反爬限制未直接抓取，程序提供带当前关键词的搜索直达入口。

## 数据与分类口径

- `adult` 标记只用于数据内部记录，**不再用于屏蔽**；所有条目都参与搜索、筛选和收藏。
- 角色、剧情、道具三组标签由标题、标签、简介和站点分类自动识别；没有明确写出的条目不会硬猜，因此部分作品只有宽泛分类。
- B站和 YouTube 的数据来自公开搜索结果，不会全量搬运平台内容，覆盖范围以当前关键词和分页为准。
- ASMR.one 与 Niconico 数量较大，内置索引收录各自最新的 14,000 / 7,000 条；之后启动检测到新内容会继续增量补充。

数据与日志位置：

```text
%LOCALAPPDATA%\AsmrHub\asmr.db      本地索引（可直接删除重建）
%LOCALAPPDATA%\AsmrHub\asmr.log     运行日志
%LOCALAPPDATA%\AsmrHub\cache\        封面缩略图缓存
```

程序会在数据版本变化时自动把内置索引合并进本地库，并保留收藏，旧版本窗口也可正常升级。

## 项目结构

```text
asmr_hub/
  config.py   站点定义与运行路径
  crawl.py    各站点抓取与增量更新
  taxonomy.py 主题、角色、剧情、道具、成人标记规则
  db.py       SQLite、筛选、搜索、收藏
  server.py   本地 HTTP API 与图片缩略图代理
  main.py     桌面窗口入口与单实例 / 升级逻辑
web/
  index.html
  static/     前端页面、样式与交互
tests/        单元与接口测试
tools/        图标生成、桌面安装、调试服务端等辅助脚本
data/seed.db  内置索引（61,539 条）
```

## 测试

```powershell
python -m pytest -q
```

覆盖数据库筛选、分类识别、B站/YouTube/Sleep Island/ASMR第一/ASMR.one/Niconico/Apple 播客解析、旧库自动升级、API 烟雾测试和成人向可见性回归测试。

## 说明

- 成人向条目默认显示；公共场合建议开启「隐私模式」模糊封面。
- 站点改版可能导致抓取失败；已有索引仍可正常使用，稍后点「更新内容」再试。
- 抖音、小红书等平台内容受登录态限制，目前通过搜索直达接入，登录后可直接在原站浏览。
- 本程序仅做聚合与跳转，不提供音视频下载或转存；如需下架某条索引，请联系仓库维护者处理。
