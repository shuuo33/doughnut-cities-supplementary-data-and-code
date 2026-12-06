"""Extract the revised DOCX body in XML order, including table paragraphs."""
import csv, hashlib, json, re, zipfile
from pathlib import Path
from xml.etree import ElementTree as E
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'inputs/source_documents/Supplementary Information_revised.docx'
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
def main():
    body=E.fromstring(zipfile.ZipFile(SOURCE).read('word/document.xml')).find('w:body',NS)
    old=list(csv.DictReader((ROOT/'inputs/previous_document_registry.csv').open(encoding='utf-8-sig')))
    norm=lambda s: re.sub(r'\s+',' ',s).strip().casefold()
    by_title={norm(r['document_title']):r for r in old}
    cities=[]; rows=[]; docs=[]; city=None; current=None
    for p in body.iter('{'+NS['w']+'}p'):
        text=''.join(t.text or '' for t in p.findall('.//w:t',NS))
        style=p.find('w:pPr/w:pStyle',NS)
        level=style.get('{'+NS['w']+'}val') if style is not None else ''
        if level=='1':
            city=text.strip(); cities.append(city); current=None
        elif level=='2' and city:
            current={'city':city,'document_title':text.strip(),'lines':[]}; docs.append(current)
        elif current is not None: current['lines'].append(text)
    citydir=ROOT/'inputs/cities';citydir.mkdir(exist_ok=True)
    audit=[]
    for ci,city in enumerate(cities,1):
        citydocs=[d for d in docs if d['city']==city]; parts=[city]
        for di,d in enumerate(citydocs,1):
            meta='\n'.join(d['lines'][:18]); previous=by_title.get(norm(d['document_title']))
            # New sources: explicit provisional registration from the printed Type metadata.
            typelines=[s for s in d['lines'][:18] if re.match(r'^\s*Type\s*:',s,re.I)]
            dtype=' '.join(typelines) or 'not specified'
            if previous:
                row=dict(previous); origin='previous registry exact title match'
            else:
                high=re.search(r'strateg|action plan|implementation agenda|monitoring report|council|committee|budget|management plan|development plan|rapport de gestion|rapport technique',dtype+' '+d['document_title'],re.I)
                medium=re.search(r'portrait|framework|report|programme|program|plan|research|recherche',dtype+' '+d['document_title'],re.I)
                row={'document_weight':'A' if high else 'B' if medium else 'C','document_type':dtype,
                     'translated':str('translated' in d['document_title'].lower()),'is_formal_policy':'','relevance':'Doughnut-related source in revised SI'}
                origin='provisional title/type rule; researcher verification required'
            row.update(city_id=ci,city=city,subdoc_id=f'C{ci:02d}D{di:02d}',document_title=d['document_title'])
            rows.append(row);parts.extend([d['document_title'],*d['lines']])
            audit.append({'city':city,'document':d['document_title'],'weight':row['document_weight'],'registration_basis':origin,'printed_metadata':meta})
        (citydir/(city.replace('/','_')+'.txt')).write_text('\n'.join(parts),encoding='utf-8')
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (ROOT/'inputs/document_registry.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    (ROOT/'inputs/registration_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    manifest={'source':str(SOURCE),'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),'cities':cities,'city_count':len(cities),'document_count':len(rows),'provisional_registrations':sum('provisional' in a['registration_basis'] for a in audit),'extraction':'All body paragraphs including table cells, in XML order; no text truncation.'}
    (ROOT/'inputs/manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2));print(json.dumps(manifest,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
