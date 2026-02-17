import os
import time
import argparse
from pathlib import Path
from DrissionPage import ChromiumPage, ChromiumOptions
from bs4 import BeautifulSoup

HTML_SKELETON = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style media="print">
  @page { margin: 10mm; }
  body { margin: 0; }
</style>
</head>
<body></body>
</html>
"""

# --- 辅助函数定义区 ---

def smart_scroll_to_bottom(page, step=400, idle_sec=0.2):
    """逐步滚动到页面底部，触发懒加载和渲染"""
    last_scroll = 0
    while True:
        page.run_js(f'window.scrollBy(0, {step});')
        time.sleep(idle_sec)
        cur_scroll = page.run_js('return window.scrollY;')
        if cur_scroll == last_scroll:
            break
        last_scroll = cur_scroll
    page.run_js('window.scrollTo(0, document.body.scrollHeight);')
    time.sleep(1.0)

def collect_head_styles(page):
    """提取页面样式"""
    js = """
    const arr = [];
    const styles = document.head ? document.head.querySelectorAll('style') : [];
    for (const st of styles) { arr.push(st.textContent || ''); }
    return arr;
    """
    try:
        styles = page.run_js(js) or []
    except:
        styles = []
    return "\n\n".join(styles)

def get_outer_html_by_xpath(page, xpath):
    """获取指定 XPath 节点的 HTML"""
    ele = page.ele(f'x:{xpath}')
    if ele is None: return ''
    return ele.html

def assemble_result_html(collected_styles, extra_css, section_htmls):
    """组装最终 HTML"""
    soup = BeautifulSoup(HTML_SKELETON, 'html.parser')
    head = soup.head
    if collected_styles.strip():
        st = soup.new_tag('style')
        st.string = collected_styles
        head.append(st)
    if extra_css.strip():
        st2 = soup.new_tag('style')
        st2.string = extra_css
        head.append(st2)
    body = soup.body
    for block in section_htmls:
        if block and block.strip():
            holder = soup.new_tag('div', attrs={"class": "extracted-content"})
            holder.append(BeautifulSoup(block, 'html.parser'))
            body.append(holder)
    return str(soup)

# --- 主逻辑区 ---

def main():
    parser = argparse.ArgumentParser(description="知乎专栏转换工具修复版")
    parser.add_argument("url", help="知乎专栏文章 URL 或 ID")
    parser.add_argument("-o", "--out", help="输出路径", default=None)
    parser.add_argument("-p", "--pdf", help="生成 PDF", action="store_true")
    parser.add_argument("-w", "--wait", type=float, default=0.2, help="滚动等待秒数")
    args = parser.parse_args()

    co = ChromiumOptions()
    # 解决部分 Mac 环境下权限导致的 PDF 打印失败
    co.set_argument('--no-sandbox')
    page = ChromiumPage(co)

    try:
        url = args.url
        if url.isdigit(): url = f'https://zhuanlan.zhihu.com/p/{url}'
        
        print(f"🚀 正在访问: {url}")
        page.get(url)
        time.sleep(2)

        # 1. 自动处理弹窗
        try:
            close_btn = page.ele('@class^=Modal-closeButton', timeout=2)
            if close_btn: close_btn.click()
        except: pass

        # 2. 获取标题
        title_ele = page.ele('x://h1[contains(@class, "Post-Title")]')
        title = title_ele.text if title_ele else f"zhihu_{int(time.time())}"
        title = "".join([c for c in title if c not in r'\/:*?"<>|']).strip()

        # 3. 滚动加载图片和公式
        print("⏬ 正在同步内容（处理图片和公式）...")
        smart_scroll_to_bottom(page, idle_sec=args.wait)

        # 4. 提取数据
        styles = collect_head_styles(page)
        mathjax_block = get_outer_html_by_xpath(page, "/html/body/div[1]")
        article_block = get_outer_html_by_xpath(page, '//*[@id="root"]/div/main/div/div[3]/div[1]/div/article/div[1]')

        # 5. 组装 HTML
        extra_css = ".RichText { background-color: white !important; padding: 20px; }"
        final_html = assemble_result_html(styles, extra_css, [mathjax_block, article_block])

        # 6. 保存 HTML
        out_name = args.out if args.out else title
        html_file = f"{out_name}.html"
        Path(html_file).write_text(final_html, encoding='utf-8')
        print(f"✅ HTML 已保存: {html_file}")

        # 7. 快速导出 PDF (核心优化：利用 CDP 协议直接打印，不启动第二个浏览器)
        if args.pdf:
            pdf_file = f"{out_name}.pdf"
            print("📑 正在调用浏览器引擎生成标准 PDF...")
            
            # 替换页面内容并微调样式以适应打印
            page.run_js("document.documentElement.innerHTML = arguments[0];", final_html)
            time.sleep(1.5) # 给公式渲染留出最后的时间

            try:
                # 使用 CDP 执行打印操作
                # landscape: False (纵向), displayHeaderFooter: False (无页眉页脚)
                res = page.run_cdp('Page.printToPDF', 
                                  landscape=False, 
                                  displayHeaderFooter=False, 
                                  printBackground=True,
                                  paperWidth=8.27,  # A4 宽度 (英寸)
                                  paperHeight=11.69 # A4 高度 (英寸)
                                 )
                
                import base64
                # CDP 返回的是 Base64 编码的 PDF 数据
                pdf_data = base64.b64decode(res['data'])
                with open(pdf_file, 'wb') as f:
                    f.write(pdf_data)
                
                print(f"✅ 真正 PDF 已生成: {pdf_file}")
            except Exception as e:
                print(f"❌ CDP 打印失败: {e}")

    finally:
        page.quit()

if __name__ == "__main__":
    main()