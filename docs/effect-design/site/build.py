from pathlib import Path
import markdown, html, re
repo='https://github.com/by77er/rattle/blob/22f14d214fb5093c11327aba9672fdf010e57c5b'
study='https://github.com/by77er/rattle/tree/95a06adaf9da452ba7c53df6b26faef9b8baacd3/docs/effect-design'
def sample(m):
    name,s=m.groups()
    s=re.sub(r'\b(fn|if|else|pub|for|let|trait|with|handle|resume|perform|match|requests|effects|requires|maintains|ensures|return|in|continue|implies)\b',r'<span>\1</span>',html.escape(s))
    return '<div class="sample"><small>'+html.escape(name)+'</small><pre>'+s+'</pre></div>'
article=Path('article.md').read_text().replace('REPO/',repo+'/').replace('STUDY',study)
article=re.sub(r"https://github.com/by77er/rattle/tree/[^)]+?\.(?:md|py)\)",lambda m:m.group().replace("/tree/","/blob/"),article)
article=re.sub(r'```([^\n]+)\n(.*?)\n```',sample,article,flags=re.S)
article=re.sub(r'@@(\w+)',r'<figure id="model-\1"></figure>',article)
nav=body=''
for chapter in article.split('\n## '):
    if not chapter.strip(): continue
    header,s=chapter.removeprefix('## ').split('\n',1)
    key,short,name=header.split(' | ')
    nav+=f'<a href="#{key}">{short}</a>'
    prose=markdown.markdown(s,extensions=['tables']).replace('<table>','<div class="scroll"><table>').replace('</table>','</table></div>')
    body+=f'<section id="{key}"><h2>{name}</h2>{prose}</section>'
Path('dist/index.html').write_text(f'''<!doctype html><html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>What can an effect prove? · Rattle research</title>
<meta name="description" content="A comparative study of effect inference, contracts and resumable handlers in Rattle, with interactive experiments.">
<link rel="stylesheet" href="style.css"><script defer src="models.js"></script></head>
<body id="top"><div id="progress"></div><div class="wrap"><header>
<a class="brand" href="#top"><svg width="33" height="34" viewBox="0 0 38 38" aria-hidden="true"><path d="M2 11 19 2 36 11 19 20Z M2 19 19 28 36 19 M2 27 19 36 36 27" fill="none" stroke="#16383a" stroke-width="2.6"/><circle cx="19" cy="11" r="4" fill="#ce441f"/></svg>Rattle</a>
<div class="tools"><a id="contents" href="#index">Contents</a><button id="print">Print</button><a href="{study}">Research files</a></div></header>
<main><div class="hero"><div><div class="eyebrow">Language design &nbsp; / &nbsp; Research study</div>
<h1>What can an<br> <i>effect</i> prove?</h1>
<p class="deck">A study of Rattle’s effect system, from a constructor that lost its guarantee to two programs that compile to identical bytes.</p></div>
<img class="art" width="570" height="475" style="height:auto" src="plate.svg" alt="Three wireframe layers labeled source, MIR and x86-64, with a red path traced through them."></div>
<div class="bar"><span>Compiler research &nbsp; · &nbsp; {round(len(article.split())/225)} min read</span><a href="{repo}/README.md">Rattle fork &nbsp; / &nbsp; 22f14d214</a></div>
<div class="layout"><nav id="index" aria-label="Chapters"><b>Contents</b>{nav}</nav><article>{body}</article></div></main>
<footer><a href="#top">Back to top</a><a href="{study}">Research notes and test fixtures</a></footer></div></body></html>''')
