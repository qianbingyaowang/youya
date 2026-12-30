# -*- coding: utf-8 -*-
"""幼雅 · `服务` 模块的 C 后端实现（0.12.22）

原生版要能当 Web 服务器用，就不能再「服务模块只能用解释器跑」。
这里放的是**原样拼进 C 源**的一段 C 代码：一个够用的 HTTP/1.1 服务端。

用法（见 zwyy/后端C.py）：

    from .网络C import 网络C
    出.append(网络C)              # 只在源码里用到 `服务` 时才拼
    参数.append("-lws2_32")       # Windows 还要加这一条

语义和解释器（`zwyy/服务.py`）对齐，但接口是「模块函数 + 请求对象方法」，
因为 C 后端不保存函数值，路由得用 `如果 / 再若` 自己串。
"""

网络C = r"""
/* ---------------- _ZY_网络：HTTP/1.1 服务端（0.12.22） ---------------- */
#ifdef _WIN32
  #include <winsock2.h>
  #include <ws2tcpip.h>
  typedef SOCKET zy_套;
  #define ZY_套无效 INVALID_SOCKET
  #define zy_套关 closesocket
#else
  #include <sys/socket.h>
  #include <netinet/in.h>
  #include <arpa/inet.h>
  #include <unistd.h>
  #include <fcntl.h>
  #include <errno.h>
  typedef int zy_套;
  #define ZY_套无效 (-1)
  #define zy_套关 close
#endif

typedef struct zy_网服 {
    zy_套 套;
    int64_t 端口;
} zy_网服;

typedef struct zy_网请 {
    zy_套 套;
    char 法[16];
    char 路[1024];
    char 查[2048];
    char 头[8192];
    char *体;
    int64_t 体长;
    int 已回;
} zy_网请;

/* 前向声明：下面几个互相调用，先把名字亮出来 */
static void zy_网完(zy_网请 *请);
static const char *zy_网解码(const char *原);

static void zy_网错(const char *做啥) {
    zy_缓 b = zy_新缓();
    zy_缓写(&b, "网络：");
    zy_缓写(&b, 做啥);
#ifdef _WIN32
    {
        char 段[64];
        snprintf(段, sizeof 段, "（错误码 %d）", WSAGetLastError());
        zy_缓写(&b, 段);
    }
#else
    zy_缓写(&b, "：");
    zy_缓写(&b, strerror(errno));
#endif
    zy_致命(zy_缓取(&b));
}

/* 一次写干净（send 可能只写一半） */
static void zy_网写全(zy_套 套, const char *文, int64_t 长) {
    int64_t 已 = 0;
    while (已 < 长) {
        int 段 = (长 - 已) > (1 << 20) ? (1 << 20) : (int)(长 - 已);
        int 写 = (int)send(套, 文 + 已, 段, 0);
        if (写 <= 0) return;      /* 对端先关了，不算本程序的错 */
        已 += 写;
    }
}

/* 从套接字读到「头结束」（\r\n\r\n），返回头长度，体暂不读 */
static int64_t zy_网读头(zy_套 套, char *缓, int64_t 容量) {
    int64_t 已 = 0;
    while (已 < 容量 - 1) {
        int 读 = (int)recv(套, 缓 + 已, (int)(容量 - 1 - 已), 0);
        if (读 <= 0) return -1;
        已 += 读;
        缓[已] = 0;
        if (已 >= 4 && strstr(缓, "\r\n\r\n")) return 已;
    }
    return -1;
}

/* 不区分大小写的比较：Windows 没有 strcasestr/strcasecmp，自己写一份 */
static int zy_网低(int c) { return (c >= 'A' && c <= 'Z') ? c + 32 : c; }
static int zy_网比i(const char *a, const char *b) {
    while (*a && *b) {
        int x = zy_网低((unsigned char)*a), y = zy_网低((unsigned char)*b);
        if (x != y) return x - y;
        a++; b++;
    }
    return zy_网低((unsigned char)*a) - zy_网低((unsigned char)*b);
}
static int zy_网比ni(const char *a, const char *b, size_t n) {
    while (n--) {
        int x = zy_网低((unsigned char)*a), y = zy_网低((unsigned char)*b);
        if (x != y) return x - y;
        if (!*a) return 0;
        a++; b++;
    }
    return 0;
}
static const char *zy_网含i(const char *串, const char *子) {
    if (!*子) return 串;
    for (; *串; 串++) {
        const char *x = 串, *y = 子;
        while (*x && *y && zy_网低((unsigned char)*x) == zy_网低((unsigned char)*y)) { x++; y++; }
        if (!*y) return 串;
    }
    return NULL;
}

/* URL 解码（%XX 与 +），结果放静态轮转缓冲，够 8 个同时活着 */
static const char *zy_网解码(const char *原) {
    static char 槽[8][4096];
    static int 轮 = 0;
    char *出 = 槽[轮++ & 7];
    int64_t i = 0, o = 0;
    while (原 && 原[i] && o < 4095) {
        if (原[i] == '%' && 原[i + 1] && 原[i + 2]) {
            int 高 = 原[i + 1], 低 = 原[i + 2];
            高 = (高 >= '0' && 高 <= '9') ? 高 - '0'
               : (高 >= 'a' && 高 <= 'f') ? 高 - 'a' + 10
               : (高 >= 'A' && 高 <= 'F') ? 高 - 'A' + 10 : -1;
            低 = (低 >= '0' && 低 <= '9') ? 低 - '0'
               : (低 >= 'a' && 低 <= 'f') ? 低 - 'a' + 10
               : (低 >= 'A' && 低 <= 'F') ? 低 - 'A' + 10 : -1;
            if (高 >= 0 && 低 >= 0) {
                出[o++] = (char)(高 * 16 + 低);
                i += 3;
                continue;
            }
        }
        if (原[i] == '+') { 出[o++] = ' '; i++; continue; }
        出[o++] = 原[i++];
    }
    出[o] = 0;
    return 出;
}

static zy_网服 *zy_网开(int64_t 端口) {
#ifdef _WIN32
    {
        static int 起过 = 0;
        if (!起过) {
            WSADATA 数据;
            if (WSAStartup(MAKEWORD(2, 2), &数据) != 0) zy_网错("初始化 winsock 失败");
            起过 = 1;
        }
    }
#endif
    zy_套 套 = socket(AF_INET, SOCK_STREAM, 0);
    if (套 == ZY_套无效) zy_网错("建套接字失败");
    {
        int 开 = 1;
        setsockopt(套, SOL_SOCKET, SO_REUSEADDR, (const char *)&开, sizeof 开);
    }
    {
        struct sockaddr_in 址;
        memset(&址, 0, sizeof 址);
        址.sin_family = AF_INET;
        址.sin_addr.s_addr = htonl(INADDR_ANY);
        址.sin_port = htons((unsigned short)端口);
        if (bind(套, (struct sockaddr *)&址, sizeof 址) != 0) {
            char 段[96];
            snprintf(段, sizeof 段, "端口 %lld 绑不上（可能被别的程序占了）",
                     (long long)端口);
            zy_网错(段);
        }
        if (listen(套, 128) != 0) zy_网错("监听失败");
    }
    {
        zy_网服 *服 = (zy_网服 *)malloc(sizeof(zy_网服));
        if (!服) zy_致命("内存不够，开不了服务");
        服->套 = 套;
        服->端口 = 端口;
        return 服;
    }
}

static zy_网请 *zy_网等(zy_网服 *服) {
    zy_套 连;
    for (;;) {
        连 = accept(服->套, NULL, NULL);
#ifdef _WIN32
        if (连 != ZY_套无效) break;
#else
        if (连 >= 0) break;
        if (errno == EINTR) continue;      /* Ctrl+C 之类打断，继续等 */
#endif
        zy_网错("接收连接失败");
    }
    zy_网请 *请 = (zy_网请 *)calloc(1, sizeof(zy_网请));
    if (!请) zy_致命("内存不够，收不下这个请求");
    请->套 = 连;
    {
        static char 临[8192];
        int64_t 长 = zy_网读头(连, 临, sizeof 临);
        if (长 <= 0) {                      /* 空连接：直接丢掉 */
            zy_套关(连);
            free(请);
            return zy_网等(服);
        }
        {
            char *头尾 = strstr(临, "\r\n\r\n");
            int64_t 头长 = 头尾 ? (头尾 - 临) + 4 : 长;
            memcpy(请->头, 临, (size_t)(头长 < (int64_t)sizeof 请->头
                                        ? 头长 : (int64_t)sizeof 请->头 - 1));
            请->头[sizeof 请->头 - 1] = 0;
            /* 请求行：方法 目标 HTTP/1.x */
            {
                char *空1 = strchr(临, ' ');
                char *空2 = 空1 ? strchr(空1 + 1, ' ') : NULL;
                if (空1 && 空2) {
                    int64_t 法长 = 空1 - 临;
                    if (法长 > 15) 法长 = 15;
                    memcpy(请->法, 临, (size_t)法长);
                    请->法[法长] = 0;
                    {
                        int64_t 目长 = 空2 - 空1 - 1;
                        char 目[2048];
                        if (目长 > 2047) 目长 = 2047;
                        memcpy(目, 空1 + 1, (size_t)目长);
                        目[目长] = 0;
                        {
                            char *问 = strchr(目, '?');
                            if (问) {
                                *问 = 0;
                                snprintf(请->查, sizeof 请->查, "%s", 问 + 1);
                            }
                        }
                        snprintf(请->路, sizeof 请->路, "%s",
                                 strcmp(目, "/") == 0 ? "/" : 目);
                    }
                }
            }
            /* Content-Length 指定长度的体；读满了才算收完 */
            {
                int64_t 要 = 0;
                const char *长头 = zy_网含i(请->头, "\r\ncontent-length:");
                if (!长头) 长头 = zy_网含i(请->头, "content-length:");
                if (长头) {
                    const char *冒 = strchr(长头, ':');
                    if (冒) 要 = strtoll(冒 + 1, NULL, 10);
                }
                if (要 > 0 && 要 < (16 << 20)) {
                    /* 超头缓冲区的那部分已经在 临 里了 */
                    int64_t 已有 = 长 - 头长;
                    if (已有 < 0) 已有 = 0;
                    if (已有 > 要) 已有 = 要;
                    请->体 = (char *)malloc((size_t)要 + 1);
                    if (!请->体) zy_致命("内存不够，收不下请求体");
                    if (已有 > 0) memcpy(请->体, 临 + 头长, (size_t)已有);
                    {
                        int64_t 已 = 已有;
                        while (已 < 要) {
                            int 读 = (int)recv(连, 请->体 + 已, (int)(要 - 已), 0);
                            if (读 <= 0) break;
                            已 += 读;
                        }
                        请->体长 = 已;
                    }
                    请->体[请->体长] = 0;
                } else {
                    请->体 = (char *)calloc(1, 1);
                    请->体长 = 0;
                }
            }
        }
    }
    return 请;
}

static const char *zy_网方法(zy_网请 *请) { return 请->法; }
static const char *zy_网路径(zy_网请 *请) { return zy_网解码(请->路); }
static const char *zy_网体(zy_网请 *请) { return 请->体 ? 请->体 : ""; }
static int64_t zy_网体长(zy_网请 *请) { return 请->体长; }

/* 查询参数：`?a=1&b=2` 里取 a，返回 URL 解码后的值，没有就是空串 */
static const char *zy_网查(zy_网请 *请, const char *名) {
    static char 空[1] = "";
    const char *游 = 请->查;
    while (游 && *游) {
        const char *段尾 = strchr(游, '&');
        size_t 段长 = 段尾 ? (size_t)(段尾 - 游) : strlen(游);
        const char *等 = memchr(游, '=', 段长);
        if (等) {
            /* 键也先解码再比：浏览器会把中文键 urlencode 成 %E5%90%8D 这种 */
            char 键原[1024];
            size_t 键长 = (size_t)(等 - 游);
            if (键长 > 1023) 键长 = 1023;
            memcpy(键原, 游, 键长);
            键原[键长] = 0;
            if (strcmp(zy_网解码(键原), 名) == 0) {
                static char 槽[8][4096];
                static int 轮 = 0;
                char *出 = 槽[轮++ & 7];
                char 原[4096];
                size_t 取值长 = 段长 - 键长 - 1;
                if (取值长 > 4095) 取值长 = 4095;
                memcpy(原, 等 + 1, 取值长);
                原[取值长] = 0;
                snprintf(出, 4096, "%s", zy_网解码(原));
                return 出;
            }
        }
        if (!段尾) break;
        游 = 段尾 + 1;
    }
    return 空;
}

/* 请求头里取一条（名字不分大小写），没有就是空串 */
static const char *zy_网头(zy_网请 *请, const char *名) {
    static char 槽[8][4096];
    static int 轮 = 0;
    char *出 = 槽[轮++ & 7];
    size_t 长 = strlen(名);
    出[0] = 0;
    {
        const char *游 = 请->头;
        while (游 && *游) {
            const char *行尾 = strstr(游, "\r\n");
            size_t 行长 = 行尾 ? (size_t)(行尾 - 游) : strlen(游);
            if (行长 > 长 && zy_网比ni(游, 名, (size_t)长) == 0 && 游[长] == ':') {
                const char *值 = 游 + 长 + 1;
                size_t 值长 = 行长 - 长 - 1;
                while (值长 && (*值 == ' ' || *值 == '\t')) { 值++; 值长--; }
                if (值长 > 4095) 值长 = 4095;
                memcpy(出, 值, 值长);
                出[值长] = 0;
                return 出;
            }
            if (!行尾) break;
            游 = 行尾 + 2;
        }
    }
    return 出;
}

static const char *zy_网状态文(int64_t 码) {
    switch (码) {
        case 200: return "OK";
        case 201: return "Created";
        case 204: return "No Content";
        case 301: return "Moved Permanently";
        case 302: return "Found";
        case 304: return "Not Modified";
        case 400: return "Bad Request";
        case 401: return "Unauthorized";
        case 403: return "Forbidden";
        case 404: return "Not Found";
        case 405: return "Method Not Allowed";
        case 413: return "Payload Too Large";
        case 500: return "Internal Server Error";
        case 502: return "Bad Gateway";
        case 503: return "Service Unavailable";
        default:  return "OK";
    }
}

/* 回一个响应并关掉连接（本项目只做 HTTP/1.1 + Connection: close，够用且省事） */
static void zy_网回(zy_网请 *请, int64_t 状态, const char *类型, const char *正文) {
    if (!请 || 请->已回) return;
    请->已回 = 1;
    {
        zy_缓 头 = zy_新缓();
        char 段[512];
        if (!类型 || !*类型) 类型 = "text/plain; charset=utf-8";
        snprintf(段, sizeof 段,
                 "HTTP/1.1 %lld %s\r\n"
                 "Content-Type: %s\r\n"
                 "Content-Length: %lld\r\n"
                 "Connection: close\r\n"
                 "Server: youya\r\n"
                 "\r\n",
                 (long long)状态, zy_网状态文(状态), 类型,
                 (long long)strlen(正文 ? 正文 : ""));
        zy_缓写(&头, 段);
        zy_网写全(请->套, zy_缓取(&头), (int64_t)strlen(zy_缓取(&头)));
    }
    if (正文 && *正文)
        zy_网写全(请->套, 正文, (int64_t)strlen(正文));
    zy_网完(请);
}

static void zy_网回文件(zy_网请 *请, const char *路径);   /* 定义在下面，这里先声明 */

/* 0.12.47：带根目录的静态文件。越界（..、绝对路径、软链跳出）一律 403，安全是默认。 */
static void zy_网回静态文件(zy_网请 *请, const char *相对, const char *根) {
    char 根实[4096], 合[8192], 实[4096];
    if (!相对) 相对 = "";
    if (!根 || !*根) 根 = ".";
#ifdef _WIN32
    if (!_fullpath(根实, 根, sizeof 根实)) { zy_网回文件(请, 相对); return; }
#else
    if (!realpath(根, 根实)) { zy_网回文件(请, 相对); return; }
#endif
    {
        char 净[4096];
        size_t 我 = 0;
        const char *p;
        const char *起;
        for (p = 相对; *p && 我 < sizeof 净 - 1; p++)
            净[我++] = (*p == '\\') ? '/' : *p;
        净[我] = 0;
        起 = 净;
        while (*起 == '/') 起++;
        snprintf(合, sizeof 合, "%s/%s", 根实, 起);
    }
#ifdef _WIN32
    if (!_fullpath(实, 合, sizeof 实)) { zy_网回文件(请, 合); return; }
#else
    if (!realpath(合, 实)) { zy_网回文件(请, 合); return; }
#endif
    {
        size_t 根长 = strlen(根实);
        int 在内 = (strncmp(实, 根实, 根长) == 0)
                && (实[根长] == '/' || 实[根长] == '\\' || 实[根长] == 0);
        if (!在内) {
            zy_网回(请, 403, "text/plain; charset=utf-8", "403 越界了（路径跑出了根目录）");
            return;
        }
    }
    zy_网回文件(请, 实);
}

static void zy_网回文(zy_网请 *请, const char *正文) {
    zy_网回(请, 200, "text/plain; charset=utf-8", 正文);
}

static void zy_网回页(zy_网请 *请, const char *正文) {
    zy_网回(请, 200, "text/html; charset=utf-8", 正文);
}

static void zy_网回JSON(zy_网请 *请, zy_值 v) {
    const char *文 = zy_转JSON(v, 0);
    zy_网回(请, 200, "application/json; charset=utf-8", 文);
}

/* 静态文件：按后缀猜类型，找不到就 404 */
static void zy_网回文件(zy_网请 *请, const char *路径) {
    FILE *f = fopen(路径, "rb");
    if (!f) {
        zy_网回(请, 404, "text/plain; charset=utf-8", "404 没有这个文件");
        return;
    }
    fseek(f, 0, SEEK_END);
    long 长 = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (长 < 0) { fclose(f); zy_网回(请, 500, NULL, "500 读不了"); return; }
    {
        char *底 = (char *)malloc((size_t)长 + 1);
        if (!底) { fclose(f); zy_网回(请, 500, NULL, "500 内存不够"); return; }
        fread(底, 1, (size_t)长, f);
        底[长] = 0;
        fclose(f);
        {
            const char *类型 = "application/octet-stream";
            const char *点 = strrchr(路径, '.');
            if (点) {
                if (!zy_网比i(点, ".html") || !zy_网比i(点, ".htm"))
                    类型 = "text/html; charset=utf-8";
                else if (!zy_网比i(点, ".css")) 类型 = "text/css; charset=utf-8";
                else if (!zy_网比i(点, ".js"))  类型 = "application/javascript; charset=utf-8";
                else if (!zy_网比i(点, ".json")) 类型 = "application/json; charset=utf-8";
                else if (!zy_网比i(点, ".png"))  类型 = "image/png";
                else if (!zy_网比i(点, ".jpg") || !zy_网比i(点, ".jpeg"))
                    类型 = "image/jpeg";
                else if (!zy_网比i(点, ".svg"))  类型 = "image/svg+xml";
                else if (!zy_网比i(点, ".txt"))  类型 = "text/plain; charset=utf-8";
            }
            zy_网回(请, 200, 类型, 底);
        }
        free(底);
    }
}

static void zy_网完(zy_网请 *请) {
    if (!请) return;
    if (请->套 != ZY_套无效) { zy_套关(请->套); 请->套 = ZY_套无效; }
    if (请->体) { free(请->体); 请->体 = NULL; }
    free(请);
}

static void zy_网关服(zy_网服 *服) {
    if (!服) return;
    if (服->套 != ZY_套无效) { zy_套关(服->套); 服->套 = ZY_套无效; }
    free(服);
}

/* TCP 客户端：连上去，返回套接字（-1 表示失败，不致命，方便重试） */
static int64_t zy_网连(const char *主机, int64_t 端口) {
    struct sockaddr_in 址;
    zy_套 套 = socket(AF_INET, SOCK_STREAM, 0);
    if (套 == ZY_套无效) return -1;
    memset(&址, 0, sizeof 址);
    址.sin_family = AF_INET;
    址.sin_port = htons((unsigned short)端口);
    if (inet_pton(AF_INET, 主机, &址.sin_addr) != 1) {
        zy_套关(套);
        return -1;
    }
    if (connect(套, (struct sockaddr *)&址, sizeof 址) != 0) {
        zy_套关(套);
        return -1;
    }
    return (int64_t)套;
}

static void zy_网发(int64_t 套号, const char *文) {
    zy_网写全((zy_套)套号, 文, (int64_t)strlen(文));
}

/* 读一段回来（最多 容量-1 字节），返回真实长度 */
static int64_t zy_网收(int64_t 套号, char *缓, int64_t 容量) {
    int 读 = (int)recv((zy_套)套号, 缓, (int)(容量 - 1), 0);
    if (读 <= 0) { 缓[0] = 0; return 0; }
    缓[读] = 0;
    return 读;
}

static void zy_网关套(int64_t 套号) {
    if (套号 >= 0) zy_套关((zy_套)套号);
}
"""
