# 把「编辑器\幼雅高亮」打包成 .vsix（VS Code 标准扩展包）
# 用法：python 编辑器\打包插件.py
import json
import os
import zipfile

根 = os.path.dirname(os.path.abspath(__file__))
源 = os.path.join(根, "幼雅高亮")
包 = json.load(open(os.path.join(源, "package.json"), encoding="utf-8"))
目标 = os.path.join(根, f"{包['name']}-{包['version']}.vsix")

清单 = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{包['name']}" Version="{包['version']}" Publisher="{包['publisher']}" />
    <DisplayName>{包['displayName']}</DisplayName>
    <Description xml:space="preserve">{包['description']}</Description>
    <Tags>幼雅,zwyy,chinese</Tags>
    <Categories>Programming Languages</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{包['engines']['vscode']}" />
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code" />
  </Installation>
  <Dependencies />
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
  </Assets>
</PackageManifest>
"""

内容类型 = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json" />
  <Default Extension=".js" ContentType="application/javascript" />
  <Default Extension=".vsixmanifest" ContentType="text/xml" />
  <Default Extension=".md" ContentType="text/markdown" />
</Types>
"""

if os.path.exists(目标):
    os.remove(目标)

with zipfile.ZipFile(目标, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("extension.vsixmanifest", 清单.encode("utf-8"))
    z.writestr("[Content_Types].xml", 内容类型.encode("utf-8"))
    for 目录, _, 文件们 in os.walk(源):
        for 名 in 文件们:
            if 名.endswith((".pyc",)):
                continue
            绝对 = os.path.join(目录, 名)
            相对 = os.path.relpath(绝对, 源).replace(os.sep, "/")
            z.write(绝对, "extension/" + 相对)

print("已打包：", 目标)
print("大小：", os.path.getsize(目标), "字节")
