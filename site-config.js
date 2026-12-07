/* ============================================================================
   site-config.js —— 全站内容配置文件（改内容只需要动这一个文件）
   ----------------------------------------------------------------------------
   页面长什么样由 index.html 决定；页面上出现的每一句话、每个数字、每个链接
   都写在本文件里。改完保存刷新即可，不用懂代码。

   ★ 使用规则
   1) 文字放在英文引号 "" 里，一句话里别混进未配对的引号（中文引号「」不受影响）。
   2) 每行结尾的英文逗号 , 别删。
   3) 图片全部放在本站 images 文件夹里，这里只写 "images/文件名.jpg"，
      想换图就把同名文件替换掉，路径不用改。
   4) 想删一项，把整个 { ... }, 删干净；想加一项，复制一段改字。

   ★ 可用的内容块类型（写在 sections[].blocks[].type 里）
     "head"      小标签 + 大标题 + 一段说明，用来给栏目开头
     "hero"      首屏大标题区（配大图、标签）
     "stats"     一排数字
     "marquee"   横向滚动的文字条
     "cards"     卡片网格（图片 + 标签 + 标题 + 说明）
     "prose"     两栏长文（左边正文，右边要点清单）
     "timeline"  竖向时间线
     "quote"     大段引用
     "apps"      应用跳转卡片（网站图标 + 名称，点击打开外部链接）
     "articles"  文章列表（缩略图 + 标题 + 摘要，点击进入文章页）
   ============================================================================ */

window.SITE = {

  /* ==========================================================================
     1. 品牌信息
     ========================================================================== */
  brand: {
    // 【博主名】顶栏左侧的大字，显示在 Tab 与浏览器标题里
    name: "RocDing",

    // 【标识字】Logo 方块里的那一个字，1 个字符最好看
    mark: "R",

    // 【一句话介绍】博主名下面的小字
    tagline: "一个普通人的折腾记录"
  },

  /* ==========================================================================
     2. 主题色（全站渐变、光晕、描边都取自这三个颜色）
     ========================================================================== */
  theme: {
    a1: "#8b5cf6",   // 主色：偏紫，负责渐变起点与大标题
    a2: "#ec4899",   // 辅色：偏品红，负责光晕与强调
    a3: "#22d3ee"    // 点缀：偏青蓝，负责高光与描边
  },

  /* ==========================================================================
     3. 界面开关（true = 开，false = 关，不加引号）
     ========================================================================== */
  ui: {
    showTabBar: true,   // 手机端底部 Tab 分页；false 则手机端也像电脑一样从上往下平铺
    swipe: true,        // 手机端左右滑动切换栏目
    desktopNav: true,   // 电脑端顶部导航条
    desktopPaged: true, // 电脑端也一页只显示一个栏目；false 则从上往下全部平铺
    navCta: false,      // 右上角那个圆角按钮（已关掉）
    reveal: true        // 元素淡入上浮动画
  },

  /* ==========================================================================
     4. 顶栏按钮
     ========================================================================== */
  cta: {
    label: "随便逛逛",      // 按钮上的字
    href: "#articles"      // #栏目id 跳本站；https://… 跳外站
  },

  /* ==========================================================================
     5. 栏目（主体内容）
     --------------------------------------------------------------------------
     每个栏目 = 手机上的一个 Tab 页 = 电脑上的一段内容，顺序就是显示顺序。
       id     栏目唯一标识，跳转链接 #id 靠它
       nav    显示在 Tab 和导航上的名字，2—3 个汉字最合适
       icon   Tab 图标（SVG 路径，不想换就保持原样）
       hidden true 则不显示
       blocks 内容块，按顺序从上往下排
     ========================================================================== */
  sections: [

    /* ========================================================================
       栏目 1 · 主页
       ======================================================================== */
    {
      id: "home",
      nav: "主页",
      icon: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
      inTab: true,
      hidden: false,
      blocks: [
        {
          /* ---- 首屏 ---- */
          type: "hero",

          // 标题上方的小胶囊文字，随便写句招呼
          eyebrow: "灯下 · 随手记",

          // 主标题第一行（白色大字，4—6 字）
          title: "光落在纸上",

          // 主标题第二行（渐变色大字，和上一行凑成一句）
          highlight: "字落在心里",

          // 主介绍：30—60 字，讲清你是谁、这里写什么
          desc: "我是 RocDing。白天在人海里赶路，夜里替自己点一盏灯：写字、拍照、拆些旧东西。这里不收藏答案，只收一路上捡到的光。",

          // 首屏大图（图片在 images 文件夹里）
          image: "images/portrait.jpg",

          // 图片下面一排小标签，3—4 个
          chips: ["夜色", "微光", "咖啡", "旧物"]
        },
        {
          /* ---- 一排数字 ---- */
          type: "stats",

          // value 是大字，label 是下面的解释，2—4 项
          items: [
            { value: "灯一盏", label: "夜里有光" },
            { value: "字几行", label: "随手记下" },
            { value: "茶半杯", label: "凉了再热" },
            { value: "路还长", label: "不急不赶" }
          ]
        },
        {
          /* ---- 横向滚动词条 ---- */
          type: "marquee",

          // 一串短词，会一直往左滚
          items: ["折腾", "拍照", "咖啡", "数码", "电影", "游戏", "随手记"]
        }
      ]
    },

    /* ========================================================================
       栏目 2 · 作品（图片 / 视频）
       ------------------------------------------------------------------------
       每条字段：
         type   "image" 图片 / "video" 视频
         title  作品名，短一点
         tag    小字标签，比如「照片 · 2024」「短片 · 8 秒」
         cover  封面图（视频也用它当封面）
         src    视频文件地址；图片可以留空，点击直接看 cover 原图
       ======================================================================== */
    {
      id: "works",
      nav: "作品",
      icon: "M3 4h18v16H3zM9.5 9l6 3.5-6 3.5z",
      inTab: true,
      hidden: false,
      blocks: [
        {
          type: "head",
          kicker: "WORKS · 图和片",
          title: "随手拍的和随手做的",
          desc: "照片、渲染图、几段短片都往这儿放。点开能放大看，视频直接播。"
        },
        {
          type: "works",
          // 每页显示几行作品：按实际列数 × rowsPerPage 自动算（桌面 2 行 8 件 / 平板 6 件 / 手机 4 件）
          // 想让每页多几行就改这个数字
          rowsPerPage: 2,
          /* 每个作品的字段：
               order  后台序号：数字越大越靠前，页面上不显示
               type   image 图片 / video 视频
               title  标题（页面显示）
               tag    右下角小字（品类 · 年份），可以不写
               cover  图片地址；先用 Unsplash 直链（?w=&h=&fit=crop&q=75 可裁任意比例），
                     也可换成每日一图接口（如 t.alcy.cc/pc、t.alcy.cc/mp），宽片长片方片都能放
               src    视频地址（type=video 时必填，本地 works/video/ 里的 mp4）
             换图只要换 cover 里的链接，比例随意，页面会按图片本身的尺寸铺砌 */
          items: [
            { order: 12, type: "image", title: "星落山脊", tag: "随手拍", cover: "https://images.unsplash.com/photo-1519681393784-d120267933ba?w=1500&h=900&fit=crop&q=75&fm=jpg" },
            { order: 11, type: "video", title: "旧胶片里的笑", tag: "短片 · 0:06", cover: "works/img/video-film.jpg", src: "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/friday.mp4" },
            { order: 10, type: "image", title: "湖上扁舟", tag: "随手拍", cover: "https://images.unsplash.com/photo-1501785888041-af3ef285b470?w=1400&h=1050&fit=crop&q=75&fm=jpg" },
            { order: 9, type: "image", title: "林间午后", tag: "随手拍", cover: "https://images.unsplash.com/photo-1497436072909-60f360e1d4b1?w=1000&h=1400&fit=crop&q=75&fm=jpg" },
            { order: 8, type: "video", title: "风过野花", tag: "短片 · 0:05", cover: "works/img/video-flower.jpg", src: "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4" },
            { order: 7, type: "image", title: "一路向西", tag: "随手拍", cover: "https://images.unsplash.com/photo-1470770841072-f978cf4d019e?w=1800&h=760&fit=crop&q=75&fm=jpg" },
            { order: 6, type: "image", title: "浪来时", tag: "随手拍", cover: "https://images.unsplash.com/photo-1518837695005-2083093ee35b?w=1200&h=1200&fit=crop&q=75&fm=jpg" },
            { order: 5, type: "image", title: "天亮之前", tag: "随手拍", cover: "https://images.unsplash.com/photo-1470252649378-9c29740c9fa8?w=1000&h=1300&fit=crop&q=75&fm=jpg" },
            { order: 4, type: "video", title: "海没说话", tag: "短片 · 0:47", cover: "works/img/video-bird.jpg", src: "https://vjs.zencdn.net/v/oceans.mp4" },
            { order: 3, type: "image", title: "云过山腰", tag: "随手拍", cover: "https://images.unsplash.com/photo-1439853949127-fa647821eba0?w=1000&h=1500&fit=crop&q=75&fm=jpg" },
            { order: 2, type: "image", title: "旧城午后", tag: "随手拍", cover: "https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?w=1100&h=1500&fit=crop&q=75&fm=jpg" },
            { order: 1, type: "image", title: "归途", tag: "随手拍", cover: "https://images.unsplash.com/photo-1493246507139-91e8fad9978e?w=1600&h=1000&fit=crop&q=75&fm=jpg" }
          ]
        }
      ]
    },

    /* ========================================================================
       栏目 3 · 文章
       ======================================================================== */
    {
      id: "articles",
      nav: "文章",
      icon: "M7 3h7l4 4v14H7zM14 3v4h4M9.5 11.5h5M9.5 15.5h3",
      inTab: true,
      hidden: false,
      blocks: [
        {
          type: "head",
          kicker: "NOTES · 随便记记",
          title: "攒了十篇，哪篇先看都行",
          desc: "都是些不过时的基础活，学会一次受用很久。我尽量讲得糙一点、好懂一点。"
        },
        {
          /* ---- 文章列表 ----
             每条字段：
               order   后台序号：数字越大排越前，页面上不显示（10 在最上面）
               title   标题，12—26 字
               desc    两行摘要，40—70 字
               image   缩略图，指向 images 文件夹
               href    点进去的地址 = 该文章自己的页面
             ------------------------------------------------------------------ */
          type: "articles",
          // 每页显示几篇，超过就自动分页（第一页 / 第二页 …）
          pageSize: 6,
          items: [
            {
              order: 10,
              title: "Git 是个时光机：再也不怕改坏了",
              desc: "给文件夹装个存档功能，改废了随时读档。分支、合并、回滚，一次讲明白。",
              image: "images/branch.jpg",
              href: "article/ten/"
            },
            {
              order: 9,
              title: "终端一小时：看着吓人，其实就那几个命令",
              desc: "黑底白字不是玄学。认路、看文件、管道搜索、改权限，用熟了比点鼠标快。",
              image: "images/code.jpg",
              href: "article/nine/"
            },
            {
              order: 8,
              title: "改了网页还是老样子？缓存干的",
              desc: "强缓存、协商缓存、no-cache 到底啥意思，还有上线后怎么让新版本立刻生效。",
              image: "images/network.jpg",
              href: "article/eight/"
            },
            {
              order: 7,
              title: "正则表达式：一度以为它加密过",
              desc: "那串奇怪符号拆开看是有语法的。集合、次数、分组，再加上几个真实场景。",
              image: "images/prism2.jpg",
              href: "article/seven/"
            },
            {
              order: 6,
              title: "给数据库加了索引，怎么还是慢",
              desc: "最左前缀、类型不对、给字段套函数，四个最常见的坑，看看你踩的是哪个。",
              image: "images/data.jpg",
              href: "article/six/"
            },
            {
              order: 5,
              title: "Docker：终于不用再重装环境了",
              desc: "镜像和容器到底啥关系，端口和数据卷怎么配，本地开发怎么一把起全套。",
              image: "images/server.jpg",
              href: "article/five/"
            },
            {
              order: 4,
              title: "按一下 F12，整个网页随便你翻",
              desc: "八个面板各管一件事：看骨架、抓请求、找卡顿、打断点，都能自己动手。",
              image: "images/sphere.jpg",
              href: "article/four/"
            },
            {
              order: 3,
              title: "为什么你的代码在别人电脑上跑不起来",
              desc: "十个有九个是依赖版本没对齐。虚拟环境、锁版本、区分开发依赖，三步搞定。",
              image: "images/chip.jpg",
              href: "article/three/"
            },
            {
              order: 2,
              title: "网页为什么越做越慢",
              desc: "先量三个数再动手：最大内容出现多快、页面乱不乱跳、点了多久有反应。",
              image: "images/wave.jpg",
              href: "article/two/"
            },
            {
              order: 1,
              title: "一个密码走天下？迟早出事",
              desc: "不用变成安全专家：一账号一密码、密码管理器、两步验证外加备份码。",
              image: "images/shield.jpg",
              href: "article/one/"
            }
          ]
        }
      ]
    },

    /* ========================================================================
       栏目 4 · 应用（外链卡片）
       ======================================================================== */
    {
      id: "links",
      nav: "应用",
      icon: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c2.5 3 2.5 15 0 18M12 3c-2.5 3-2.5 15 0 18",
      inTab: true,
      hidden: false,
      blocks: [
        {
          type: "head",
          kicker: "LINKS · 常逛的",
          title: "我平时都泡在哪些网站",
          desc: "干活的和摸鱼的都在下面，自己挑。"
        },
        {
          /* ---- 应用卡片 ----
             groups 是分组，每组有 label（分类名）和 items（卡片）。
             每张卡片：name 网站名 / sub 小字 / href 完整网址 /
                       icon 图标网址，留空则自动用名字首字做渐变图标
             ------------------------------------------------------------------ */
          type: "apps",
          groups: [
            {
              label: "看视频",
              items: [
                { name: "哔哩哔哩", sub: "bilibili.com", href: "https://www.bilibili.com", icon: "images/icons/bilibili.png" },
                { name: "腾讯视频", sub: "v.qq.com", href: "https://v.qq.com", icon: "images/icons/tencent.png" },
                { name: "优酷", sub: "youku.com", href: "https://www.youku.com", icon: "images/icons/youku.png" },
                { name: "抖音", sub: "douyin.com", href: "https://www.douyin.com", icon: "images/icons/douyin.png" }
              ]
            },
            {
              label: "找图用",
              items: [
                { name: "Unsplash", sub: "unsplash.com", href: "https://unsplash.com", icon: "images/icons/unsplash.png" },
                { name: "花瓣", sub: "huaban.com", href: "https://huaban.com", icon: "" },
                { name: "500px", sub: "500px.com", href: "https://500px.com", icon: "" }
              ]
            },
            {
              label: "冲浪和工具",
              items: [
                { name: "百度", sub: "baidu.com", href: "https://www.baidu.com", icon: "images/icons/baidu.png" },
                { name: "知乎", sub: "zhihu.com", href: "https://www.zhihu.com", icon: "images/icons/zhihu.png" },
                { name: "微博", sub: "weibo.com", href: "https://weibo.com", icon: "images/icons/weibo.png" },
                { name: "GitHub", sub: "github.com", href: "https://github.com", icon: "images/icons/github.png" }
              ]
            }
          ]
        }
      ]
    },

    /* ========================================================================
       栏目 5 · 关于
       ======================================================================== */
    {
      id: "insights",
      nav: "关于",
      icon: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6",
      inTab: true,
      hidden: false,
      blocks: [
        {
          type: "head",
          kicker: "ABOUT · 灯下闲话",
          title: "把日子过成自己的样子",
          desc: "人间一趟，不过是眼里存点光，手里有点事。"
        },
        {
          /* ---- 两栏长文：左边正文，右边要点 ---- */
          type: "prose",

          // 正文段落（2—3 段就够，第一段会自动放大）
          paragraphs: [
            "我是 RocDing。白天在人海里赶路，夜里在屏幕前点一盏灯，喜欢把旧东西拆开，看看里面到底藏着什么。",
            "这里不放什么大道理，只攒些被反复嚼过的碎念。你若恰好路过，就当作是同路人递来的一盏清茶，喝完就走，不必道谢。"
          ],

          // 右侧清单的小标题
          asideTitle: "灯下，几件小事",

          // 右侧要点：title 短标题，desc 一句解释
          aside: [
            { title: "话留半句", desc: "说七分，留三分给风。懂的点头，不懂的摇头，都不打紧。" },
            { title: "词要焐热", desc: "再硬的道理，也先在掌心焐暖了再说，递出去才不烫人。" },
            { title: "灯要挑亮", desc: "错了就把灯芯挑一挑，照见自己的影子，也照亮下一步。" }
          ]
        }
      ]
    }

    /* 想加第 5 个栏目？把上面任意一段 { id: "…", nav: "…", icon: "…", blocks: [...] }
       复制到本行逗号后面，改掉 id（不能重复）、nav 和内容即可。 */
  ],

  /* ==========================================================================
     6. 页脚
     ========================================================================== */
  footer: {
    // 版权那行字，年份每年手动改一下
    copy: "© 2026 RocDing · 闲时写字，忙时生活",

    // 页脚链接前面那个小标题（不想要就改成 ""）
    linkLabel: "友情链接",

    // 页脚链接：2—4 个；写 https://… 会自动在新窗口打开
    links: [
      { label: "百度", href: "https://www.baidu.com" },
      { label: "GitHub", href: "https://github.com" }
    ]
  }
};
