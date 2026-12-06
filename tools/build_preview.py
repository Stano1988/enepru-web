"""Generate a standalone, non-sending HTML preview from public default content."""
import base64,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app
site=json.loads((app.ROOT/'content.default.json').read_text());s=app.render('uvod',site,1)
s=s.replace('<p>' + site['texts']['pricing_intro'] + '</p>', '<p>' + site['texts']['pricing_intro'] + '</p><p class="preview-tariff-note">Pracovní ceník. Pásma a sazby se ještě porovnají s příručním ceníkem ENEPRU.</p>', 1)
s=re.sub(r'<link rel="canonical"[^>]+>','',s)
s=re.sub(r'<link rel="stylesheet" href="/static/([^"]+)">',lambda m:'<style>'+app.ROOT.joinpath('static',m[1]).read_text()+'</style>',s)
s=re.sub(r'src="/static/([^"/]+\.webp)"',lambda m:'src="data:image/webp;base64,'+base64.b64encode(app.ROOT.joinpath('static',m[1]).read_bytes()).decode()+'"',s)
s=re.sub(r'href="/(penb|pasporty|cenik|dotazy|kontakty|gdpr|podminky|cookies)(#[^"]*)?"',lambda m:'href="#'+(m[2][1:] if m[2] else m[1])+'"',s)
s=s.replace('href="/#cena"', 'href="#cena"')
s=s.replace('href="/"','href="#uvod"').replace('<a href="/admin">Administrace</a>','<span>Správa textů a cen: po spuštění webu na hostingu na adrese /admin</span>')
s=s.replace('<script src="/site-data.js"></script>','<script>window.SITE='+json.dumps({k:site[k] for k in ('pricing','ui','seo','mapBands')},ensure_ascii=True).replace('<','\\u003c')+';</script>')
s=re.sub(r'url\("/static/([^"/]+\.woff2)"\)', lambda m:'url("data:font/woff2;base64,' + base64.b64encode((app.ROOT / 'static' / m[1]).read_bytes()).decode() + '")', s)
nav = '''(() => {
  const anchors = {'cena':'cenik','quote-form':'cenik','typ-rodinny':'cenik','typ-bytovy':'cenik','typ-jiny':'cenik','contact-form':'kontakty','pasport-form':'pasporty'};
  function show(){
    const id = location.hash.slice(1) || 'uvod';
    const route = anchors[id] || (Object.keys(SITE.seo).includes(id) ? id : 'uvod');
    document.querySelectorAll('main > .page').forEach(section => section.hidden = section.id !== route);
    document.querySelectorAll('.header nav a').forEach(link => {
      if (link.hash === '#' + route) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    document.title = SITE.seo[route].title;
    document.dispatchEvent(new CustomEvent('site:routechange', {detail: {route}}));
    if (anchors[id]) {
      const target = document.getElementById(id.startsWith('typ-') || id === 'cena' ? 'quote-form' : id);
      target.tabIndex = -1;
      target.focus({preventScroll:true});
      target.scrollIntoView();
    } else scrollTo(0,0);
  }
  addEventListener('hashchange',show);
  show();
})();'''
s=s.replace('<script src="/static/navigation.js"></script>','<script>'+nav+'</script>')
for name in ('building-scene.js', 'sample-viewer.js', 'calculator.js'):
    s = s.replace(f'<script src="/static/{name}"></script>', '<script>' + (app.ROOT / 'static' / name).read_text() + '</script>')
s=s.replace('<script src="/static/forms.js"></script>','<script>document.querySelectorAll("form").forEach(f=>{f.addEventListener("submit",e=>e.preventDefault());f.querySelector("[data-send]").disabled=true;});document.querySelector(".preview").textContent="Samostatný náhled · formuláře a přílohy se neodesílají";</script>')
out=Path(sys.argv[1]) if len(sys.argv)>1 else app.ROOT/'nahled.html';out.write_text(s);print(out)
