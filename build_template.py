"""Embeds src/webapp/app.py into template.base.yaml -> template.yaml (run after editing the app)."""
import re
base = open("template.base.yaml", encoding="utf-8").read()
app = open("src/webapp/app.py", encoding="utf-8").read().rstrip("\n").split("\n")
assert "${" not in "\n".join(app), "app.py must not contain ${ (CloudFormation Sub syntax)"
m = re.search(r"^( *)@@APP@@$", base, re.M)
indent = m.group(1)
body = "\n".join((indent + l) if l else "" for l in app)
open("template.yaml", "w", encoding="utf-8").write(base.replace(m.group(0), body))
print("template.yaml written")
