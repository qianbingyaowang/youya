// 幼雅 VS Code 扩展：语法高亮由 tmLanguage 负责，这里负责「类型诊断」。
// 原理：调 `python 幼雅.py 检查 <文件> --json`，把返回的错误变成波浪线。

const vscode = require('vscode');
const cp = require('child_process');
const path = require('path');
const fs = require('fs');

let 诊断 = null;
let 定时器 = null;
let 输出 = null;

function 取配置() {
    const c = vscode.workspace.getConfiguration('zwyy');
    return {
        python: c.get('python', 'python'),
        root: c.get('root', ''),
    };
}

// 找幼雅项目根（含 幼雅.py 的目录）
function 找根(文档) {
    const 配置 = 取配置();
    if (配置.root && fs.existsSync(path.join(配置.root, '幼雅.py'))) {
        return 配置.root;
    }
    const 文件夹们 = vscode.workspace.workspaceFolders || [];
    for (const f of 文件夹们) {
        const p = f.uri.fsPath;
        if (fs.existsSync(path.join(p, '幼雅.py'))) return p;
    }
    // 从被检查文件往上找
    let 当前 = path.dirname(文档.uri.fsPath);
    for (let i = 0; i < 6; i++) {
        if (fs.existsSync(path.join(当前, '幼雅.py'))) return 当前;
        const 上 = path.dirname(当前);
        if (上 === 当前) break;
        当前 = 上;
    }
    // 兜底：本机默认安装位置
    for (const p of ['D:\\幼雅', 'C:\\幼雅']) {
        if (fs.existsSync(path.join(p, '幼雅.py'))) return p;
    }
    return null;
}

function 检查(文档) {
    if (!诊断) return;
    if (文档.languageId !== 'zwyy') return;
    if (文档.uri.scheme !== 'file') return;

    const 根 = 找根(文档);
    if (!根) {
        诊断.set(文档.uri, []);
        输出.appendLine('找不到幼雅项目根目录（需要含 幼雅.py），' +
            '请在设置里填 `zwyy.root`。');
        return;
    }

    const 配置 = 取配置();
    const 参数 = [path.join(根, '幼雅.py'), '检查', 文档.uri.fsPath, '--json'];
    const 环境 = Object.assign({}, process.env, { PYTHONUTF8: '1' });

    cp.execFile(配置.python, 参数, {
        cwd: 根,
        env: 环境,
        timeout: 15000,
        maxBuffer: 4 * 1024 * 1024,
        windowsHide: true,
    }, (错误, 标准输出) => {
        let 结果 = null;
        const 文本 = (标准输出 || '').trim();
        const 起 = 文本.indexOf('{');
        if (起 >= 0) {
            try { 结果 = JSON.parse(文本.slice(起)); } catch (e) { /* 解析失败 */ }
        }
        if (!结果) {
            // 解析都失败（语法错误在 JSON 之前就退出）——把 stderr 打出来
            诊断.set(文档.uri, []);
            return;
        }
        const 列表 = [];
        for (const 项 of 结果.错误 || []) {
            const 行 = Math.max(0, (项.行 || 1) - 1);
            const 列 = Math.max(0, (项.列 || 1) - 1);
            const 行文本 = 文档.lineAt(Math.min(行, 文档.lineCount - 1)).text;
            const 长 = Math.max(1, 项.长度 || 1);
            const 范围 = new vscode.Range(行, 列,
                行, Math.min(列 + 长, Math.max(行文本.length, 列 + 1)));
            const 消息 = 项.提示 ? `${项.消息}\n💡 ${项.提示}` : 项.消息;
            const d = new vscode.Diagnostic(范围, 消息,
                vscode.DiagnosticSeverity.Error);
            d.source = '幼雅';
            d.code = 项.类别 || '';
            列表.push(d);
        }
        诊断.set(文档.uri, 列表);
    });
}

// 光标处问一句「这个词是什么类型、定义在哪」——走 `zwyy 悬停 … --json`
function 查光标(文档, 位置) {
    const 根 = 找根(文档);
    if (!根) return Promise.resolve(null);
    const 配置 = 取配置();
    const 参数 = [
        path.join(根, '幼雅.py'), '悬停', 文档.uri.fsPath,
        String(位置.line + 1), String(位置.character + 1), '--json',
    ];
    const 环境 = Object.assign({}, process.env, { PYTHONUTF8: '1' });
    return new Promise(完成 => {
        cp.execFile(配置.python, 参数, {
            cwd: 根,
            env: 环境,
            timeout: 8000,
            maxBuffer: 4 * 1024 * 1024,
            windowsHide: true,
        }, (错误, 标准输出) => {
            const 文本 = (标准输出 || '').trim();
            const 起 = 文本.indexOf('{');
            if (起 < 0) return 完成(null);
            try {
                const 结果 = JSON.parse(文本.slice(起));
                完成(结果 && Object.keys(结果).length ? 结果 : null);
            } catch (e) {
                完成(null);
            }
        });
    });
}

function 延后检查(文档) {
    if (定时器) clearTimeout(定时器);
    定时器 = setTimeout(() => 检查(文档), 500);
}

function activate(上下文) {
    诊断 = vscode.languages.createDiagnosticCollection('zwyy');
    输出 = vscode.window.createOutputChannel('幼雅');
    上下文.subscriptions.push(诊断, 输出);

    上下文.subscriptions.push(
        vscode.languages.registerHoverProvider('zwyy', {
            async provideHover(文档, 位置) {
                const 结果 = await 查光标(文档, 位置);
                if (!结果 || !结果.词) return null;
                const 内容 = new vscode.MarkdownString();
                内容.appendMarkdown('**' + 结果.词 + '**');
                if (结果.类型) 内容.appendMarkdown('：`' + 结果.类型 + '`');
                if (结果.定义) {
                    内容.appendMarkdown('\n\n定义在 ' + 结果.定义.行 + ' 行 ' +
                        结果.定义.列 + ' 列（' + 结果.定义.种类 + '）');
                }
                return new vscode.Hover(内容);
            },
        }),
        vscode.languages.registerDefinitionProvider('zwyy', {
            async provideDefinition(文档, 位置) {
                const 结果 = await 查光标(文档, 位置);
                if (!结果 || !结果.定义) return null;
                const 行 = Math.max(0, 结果.定义.行 - 1);
                const 列 = Math.max(0, 结果.定义.列 - 1);
                return new vscode.Location(文档.uri, new vscode.Position(行, 列));
            },
        }),
        vscode.commands.registerCommand('zwyy.check', () => {
            const 编 = vscode.window.activeTextEditor;
            if (!编) return;
            if (编.document.languageId !== 'zwyy') {
                vscode.window.showInformationMessage('当前文件不是 .zwyy');
                return;
            }
            检查(编.document);
            vscode.window.setStatusBarMessage('幼雅：正在检查…', 1500);
        })
    );

    上下文.subscriptions.push(
        vscode.workspace.onDidOpenTextDocument(d => 检查(d)),
        vscode.workspace.onDidSaveTextDocument(d => 检查(d)),
        vscode.workspace.onDidChangeTextDocument(e => 延后检查(e.document)),
        vscode.window.onDidChangeActiveTextEditor(编 => {
            if (编) 检查(编.document);
        })
    );

    if (vscode.window.activeTextEditor) 检查(vscode.window.activeTextEditor.document);
}

function deactivate() {
    if (定时器) clearTimeout(定时器);
}

module.exports = { activate, deactivate };
