#!/usr/bin/env python3
"""Export accessible Reddit posts to an Obsidian vault using authorized Reddit API access."""
import argparse, os, json, re, time
from pathlib import Path
from datetime import datetime, timezone
import praw

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output', default='r-study-vault')
p.add_argument('--subreddit', default='study')
p.add_argument('--comments', type=int, default=20, help='Maximum selected comments per post')
p.add_argument('--expand', type=int, default=2, help='MoreComments expansions per post')
p.add_argument('--ocr', action='store_true', help='OCR public image attachments with local Tesseract')
a=p.parse_args()
root=Path(a.output); root.mkdir(parents=True,exist_ok=True)
posts=root/'Posts'; posts.mkdir(exist_ok=True)
reddit=praw.Reddit(client_id=os.environ['REDDIT_CLIENT_ID'],client_secret=os.environ['REDDIT_CLIENT_SECRET'],user_agent=os.environ.get('REDDIT_USER_AGENT','desktop:obsidian-study-export:1.0 (personal research)'))
sub=reddit.subreddit(a.subreddit)
terms=['study','active recall','spaced repetition','flashcards','anki','memorization','memory','exam','revision','notes','highlighting','textbook','pomodoro','focus','concentration','procrastination','motivation','discipline','routine','schedule','burnout','sleep','productivity','learning','medical','university','deep work','practice','study tips','study methods','reading','test','retrieval','interleaving','mind map','distraction','phone','consistency','time management']
errors=[]; seen={}; sources={}
def collect(label, factory):
    try:
        for s in factory():
            seen[s.id]=s; sources.setdefault(s.id,set()).add(label)
        print(label, 'unique total:',len(seen),flush=True)
    except Exception as e:
        errors.append(f'{label}: {e}'); print(errors[-1],flush=True)
for sort in ['new','hot','rising']:
    collect(sort,lambda sort=sort:getattr(sub,sort)(limit=None))
for sort in ['top','controversial']:
    for period in ['all','year','month','week','day']:
        collect(f'{sort}/{period}',lambda sort=sort,period=period:getattr(sub,sort)(time_filter=period,limit=None))
for term in terms:
    for sort in ['relevance','new','top']:
        collect(f'search/{term}/{sort}',lambda term=term,sort=sort:sub.search(term,sort=sort,time_filter='all',limit=None))

def images(s):
    urls=[]
    if getattr(s,'is_gallery',False):
        for item in getattr(s,'gallery_data',{}).get('items',[]):
            m=getattr(s,'media_metadata',{}).get(item['media_id'],{})
            u=m.get('s',{}).get('u');
            if u: urls.append(u.replace('&amp;','&'))
    elif re.match(r'https://(?:i\.redd\.it|preview\.redd\.it)/',s.url): urls.append(s.url)
    return urls

def ocr(url):
    import requests, pytesseract, io
    from PIL import Image
    with requests.get(url,timeout=30,stream=True) as r:
        r.raise_for_status(); data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>20_000_000: raise ValueError('Image exceeds 20 MB')
    return pytesseract.image_to_string(Image.open(io.BytesIO(data)))

for i,s in enumerate(seen.values(),1):
    path=posts/f'{s.id}.md'
    if path.exists(): continue
    try:
        date=datetime.fromtimestamp(s.created_utc,timezone.utc).isoformat()
        link='https://www.reddit.com'+s.permalink
        body=s.selftext or '*No text body (link or media post).*'
        lines=['---',f'title: {json.dumps(s.title,ensure_ascii=False)}',f'reddit_id: {s.id}',f'date: "{date}"',f'score: {s.score}',f'comment_count: {s.num_comments}',f'source: {json.dumps(link)}','tags: [reddit, study]','---','',f'# {s.title}','',f'Original: {link}',f'External/media URL: {s.url}','', '## Original post','',body,'','## Images','']
        for url in images(s):
            lines.extend([f'![Original image]({url})',''])
            if a.ocr:
                try: lines.extend(['### OCR (unverified)',ocr(url),''])
                except Exception as e: lines.append(f'OCR failed: {e}')
        lines.extend(['','## Selected comments (ranked by score)',''])
        try:
            s.comment_sort='top'; s.comments.replace_more(limit=a.expand)
            cs=sorted(s.comments.list(),key=lambda c:c.score,reverse=True)
            for c in [c for c in cs if c.body not in ('[deleted]','[removed]')][:a.comments]:
                lines.extend([f'### Comment — score {c.score}',f'https://www.reddit.com{c.permalink}','',c.body,''])
        except Exception as e:
            lines.append(f'Comment retrieval incomplete: {e}'); errors.append(f'{s.id} comments: {e}')
        lines.extend(['## Discovery routes',', '.join(sorted(sources[s.id]))])
        tmp=path.with_suffix('.tmp'); tmp.write_text('\n'.join(lines),encoding='utf-8'); tmp.replace(path)
        print(f'{i}/{len(seen)} {s.id}',flush=True)
    except Exception as e: errors.append(f'{s.id}: {e}')
files=sorted(posts.glob('*.md'))
(root/'Index.md').write_text(f'# r/{a.subreddit} archive\n\n{len(files)} saved posts. Listings and searches are not exhaustive.\n\n'+'\n'.join(f'- [[Posts/{f.stem}|{f.read_text(encoding="utf-8").split("# ",1)[1].splitlines()[0]}]]' for f in files),encoding='utf-8')
(root/'Extraction log.md').write_text(f'# Extraction log\n\nDiscovered this run: {len(seen)}\n\nSaved total: {len(files)}\n\nErrors:\n'+'\n'.join(errors),encoding='utf-8')
print('Saved',len(files),'posts to',root)
