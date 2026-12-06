(async()=>{
function quote(pricing, {building, purpose, size, survey, region, passport, express = false, printDelivery = false, printExtra = 0}) {
  const rateIndex = size.startsWith('area-') ? Number(size.slice(5)) : Number(size);
  const base = building === 'other' ? pricing.other?.[purpose] ?? null : size === 'custom' ? null : pricing[building]?.[purpose]?.[rateIndex] ?? null;
  const needsSurvey = purpose === 'sale' && survey;
  const travel = needsSurvey ? pricing.regions[region] : 0;
  const onRequest = base === null || (needsSurvey && travel == null);
  const expressFee = express ? pricing.expressFee : 0;
  const printFee = printDelivery ? pricing.printDeliveryFee + printExtra * pricing.printExtraFee : 0;
  const result = {base, travel: travel ?? null, expressFee, total: onRequest ? null : base + travel + expressFee + printFee, onRequest, passport: Boolean(passport), express: Boolean(express)};
  if (printDelivery) Object.assign(result, {printFee, printCopies: 2 + printExtra});
  return result;
}

const $ = id => document.getElementById(id);
const copy = window.SITE.ui;
const t = (key, fallback, values = {}) => {
  let value = copy[key] ?? fallback;
  for (const [name, replacement] of Object.entries(values)) value = value.replaceAll('{' + name + '}', replacement);
  return value;
};
window.enepruText = t;
const money = value => new Intl.NumberFormat('cs-CZ').format(value) + ' Kč';
const form = $('quote-form');
form.addEventListener('submit', event => event.preventDefault());
$('year').textContent = new Date().getFullYear();

$('passport-form').addEventListener('submit', event => event.preventDefault());
try {
  const pricing = window.SITE.pricing;
  for (const [name, price] of Object.entries(pricing.regions)) {
    const option = document.createElement('option');
    option.value = name;
    option.textContent = name + ' · ' + (price === null ? t('ui_region_request','na dotaz, od {price}',{price:money(pricing.travelOnRequestFrom)}) : '+' + money(price));
    $('region').append(option);
  }
  function regionPrice(name) {
    const price = pricing.regions[name];
    return price === null ? t('ui_region_request','na dotaz, od {price}',{price:money(pricing.travelOnRequestFrom)}) : '+' + money(price);
  }
  const regionControls = [...document.querySelectorAll('[data-region]')];
  regionControls.forEach(control => {
    const name = control.dataset.region;
    control.setAttribute('aria-label', name + ', ' + t('ui_travel','výjezd se zaměřením') + ' ' + regionPrice(name));
    control.dataset.band = pricing.regions[name] === null ? 'request' : String(pricing.regions[name]);
    if(control.tagName.toLowerCase()==='path' && window.SITE.mapBands?.[name])control.style.fill=window.SITE.mapBands[name];
    if (control.querySelector('title')) control.querySelector('title').textContent = name + ': ' + regionPrice(name);
    control.addEventListener('click', () => {
      $('region').value = name;
      update();
    });
    if (control.tagName.toLowerCase() === 'path') control.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        $('region').value = name;
        update();
      }
    });
  });
  function populateSizes(select, house) {
    const labels = house
      ? t('ui_house_area_sizes', 'Do 150 m²|Nad 150 do 250 m²|Nad 250 m²').split('|')
      : t('ui_apartment_sizes', 'Do 500 m²|Nad 500 do 1 000 m²|Nad 1 000 do 2 000 m²|Nad 2 000 do 3 000 m²|Nad 3 000 m² — na dotaz').split('|');
    const previous = select.value;
    const options = labels.map((label, i) => new Option(label, house ? 'area-' + i : i === 4 ? 'custom' : String(i)));
    select.replaceChildren(...options);
    if (options.some(option => option.value === previous)) select.value = previous;
  }

  const requestDetails = $('request-details');
  const overview = $('quote-overview');
  const overviewDetails = $('quote-summary');
  const wideLayout = window.matchMedia('(min-width: 881px)');
  const header = document.querySelector('.header');
  if ('ResizeObserver' in window) {
    new ResizeObserver(() => {
      const offset = getComputedStyle(header).position === 'sticky' ? header.offsetHeight : 0;
      document.documentElement.style.setProperty('--overview-top', offset + 12 + 'px');
    }).observe(header);
  }
  overviewDetails.open = wideLayout.matches;
  wideLayout.addEventListener('change', event => { overviewDetails.open = event.matches; });
  $('quote-summary-request').addEventListener('click', () => {
    if (!wideLayout.matches) overviewDetails.open = false;
    requestDetails.open = true;
    requestDetails.querySelector('summary').focus({preventScroll: true});
    requestDetails.scrollIntoView({block: 'start'});
  });

  const unknownPrice = t('ui_on_request', 'Na dotaz');
  const formatPrice = value => value === null ? unknownPrice : money(value);
  const motion = window.matchMedia('(prefers-reduced-motion: no-preference)');

  function showPrice(element, price) {
    if (element.textContent === price) return;
    element.textContent = price;
    if (motion.matches && typeof element.animate === 'function' && element.getClientRects().length) {
      element.animate([{opacity: .6, transform: 'translateY(3px)'}, {opacity: 1, transform: 'none'}], 220);
    }
  }
  function updateOverview(result, building, survey, region) {
    const buildingOption = form.querySelector('input[name="building"]:checked');
    const processingOption = form.querySelector('input[name="processing"]:checked');
    $('quote-summary-building').textContent = buildingOption.nextElementSibling.textContent.trim();
    $('quote-summary-purpose').textContent = $('purpose').selectedOptions[0].textContent;
    $('quote-summary-area-row').hidden = building === 'other';
    $('quote-summary-area').textContent = $('size').selectedOptions[0]?.textContent || '';
    $('quote-summary-processing').textContent = processingOption.nextElementSibling.querySelector('strong').textContent;
    $('quote-summary-base').textContent = formatPrice(result.base);
    $('quote-summary-survey-row').hidden = !survey;
    $('quote-summary-survey-label').textContent = t('ui_travel', 'Výjezd se zaměřením') + ' · ' + region;
    $('quote-summary-survey').textContent = result.travel === null
      ? t('ui_price_from', 'od {price} (na dotaz)', {price: money(pricing.travelOnRequestFrom)})
      : money(result.travel);
    $('quote-summary-express-row').hidden = !result.express;
    $('quote-summary-express').textContent = money(result.expressFee);
    $('quote-summary-print-row').hidden = result.printCopies === undefined;
    $('quote-summary-print').textContent = result.printCopies ? result.printCopies + ' výtisky · ' + money(result.printFee) : '';
    $('quote-summary-passport-row').hidden = !result.passport;
    const total = formatPrice(result.total);
    showPrice($('quote-summary-total'), total);
    $('quote-summary-note').textContent = result.onRequest
      ? t('ui_price_request', 'Cena vyžaduje potvrzení')
      : t('ui_tax', 'Nejsme plátci DPH.');
    overview.hidden = false;
  }

  let previousBuilding = null;
  function update(selectedSize) {
    const building = form.elements.building.value;
    if (building !== previousBuilding) {
      const house = building === 'house';
      populateSizes($('size'), house);
      $('size-title').textContent = t('ui_size_apartment', 'Podlahová plocha');
      $('size-note').textContent = house
        ? t('ui_house_area_note', 'Vyberte pásmo podle celkové podlahové plochy rodinného domu.')
        : t('ui_area_note', 'Vyberte podlahovou plochu celé budovy.');
      previousBuilding = building;
    }
    if (selectedSize) $('size').value = selectedSize;
    const sale = $('purpose').value === 'sale';
    $('size-label').hidden = building === 'other';
    $('size-note').hidden = building === 'other';
    $('survey-option').hidden = !sale;
    $('documentation-note').hidden = sale;
    if (!sale) $('survey').checked = false;
    $('region-panel').hidden = !$('survey').checked;
    regionControls.forEach(control => control.setAttribute('aria-pressed',String(control.dataset.region === $('region').value)));
    $('map-selection').textContent = $('region').value + ' · ' + t('ui_travel','výjezd se zaměřením') + ' ' + regionPrice($('region').value);
    const express = $('express').checked;
    $('express-fee').textContent = '+' + money(pricing.expressFee);
    const survey = $('survey').checked;
    const region = $('region').value;
    const printDelivery = $('print-delivery').checked;
    $('print-extra-label').hidden = !printDelivery;
    $('print-extra').disabled = !printDelivery;
    const printExtra = printDelivery ? Math.max(0, Math.min(99, Math.trunc(Number($('print-extra').value) || 0))) : 0;
    form.dataset.printExtra = String(printExtra);
    const result = quote(pricing, {printDelivery, printExtra, building, purpose: $('purpose').value, size: $('size').value, survey, region, passport: $('passport').checked, express});
    updateOverview(result, building, survey, region);
    form.dataset.quoteSnapshot = JSON.stringify(result);
    $('price-label').textContent = result.onRequest ? t('ui_price_request','Cena vyžaduje potvrzení') : $('survey').checked ? t('ui_price_survey','PENB včetně zaměření') : t('ui_price_penb','Cena PENB');
    $('price').textContent = formatPrice(result.total);
    const parts = [t('ui_tax','Nejsme plátci DPH.')];
    if (building === 'other' && result.base === null) parts.unshift(t('ui_other','U jiné stavby cenu stanovíme podle typu, velikosti a dostupných podkladů.'));
    if ($('survey').checked && result.base !== null) parts.unshift(t('ui_quote_breakdown','PENB {base} + zaměření {travel}.',{base:money(result.base),travel:result.travel === null ? t('ui_price_from','od {price} (na dotaz)',{price:money(pricing.travelOnRequestFrom)}) : money(result.travel)}));
    if (express) parts.push(t('ui_express_breakdown','Expresní PENB do 5 pracovních dnů: +{price}.',{price:money(result.expressFee)}));
    if (result.printCopies) parts.push('Tištěné výtisky (' + result.printCopies + ' ks): +' + money(result.printFee) + '.');
    if (result.passport) parts.push(t('ui_passport_price','Pasport: individuální nabídka, není zahrnut v součtu.'));
    $('price-detail').textContent = parts.join(' ');
  }
  const directBuilding = {'#typ-rodinny': 'house', '#typ-bytovy': 'apartment', '#typ-jiny': 'other'};
  function applyBuildingLink() {
    const building = directBuilding[location.hash];
    if (building && form.elements.building.value !== building) {
      form.elements.building.value = building;
      update();
    }
  }
  document.addEventListener('site:routechange', applyBuildingLink);
  applyBuildingLink();
  $('print-extra').addEventListener('input', () => update());

  form.addEventListener('change', () => update());
  $('passport-link').addEventListener('click', () => {$('passport').checked = true; update();});
  document.addEventListener('pricing-update', () => {
    Object.assign(pricing, window.SITE.pricing);
    for (const option of $('region').options) option.textContent = option.value + ' · ' + regionPrice(option.value);
    regionControls.forEach(control => {
      const fee = pricing.regions[control.dataset.region];
      control.dataset.band = fee === null ? 'request' : String(fee);
    });
    update();
  });
  update();
} catch (error) {
  $('quote-overview').hidden = true;
  $('price').textContent = t('ui_unavailable','Nedostupná');
  $('price-detail').textContent = t('ui_pricing_error','Ceník se nepodařilo načíst. Obnovte stránku a zkuste to znovu.');
}
document.querySelectorAll('[data-upload]').forEach(input => input.addEventListener('change', () => {
  const files = [...input.files];
  const invalid = files.length > 10 || files.reduce((sum,file) => sum + file.size,0) > 15 * 1024 * 1024 || files.some(file => file.size > 10 * 1024 * 1024 || !/\.(pdf|jpe?g|png|zip)$/i.test(file.name));
  const output = $(input.dataset.message);
  output.replaceChildren();
  if (invalid) {
    output.textContent = t('ui_upload_invalid','Výběr byl zrušen. Použijte PDF, JPG, PNG nebo ZIP do 10 MB na soubor, nejvýše 10 souborů a 15 MB celkem.');
    input.value = '';
    return;
  }
  if (!files.length) return;
  const list = document.createElement('ul');
  files.forEach(file => {
    const item = document.createElement('li');
    item.textContent = file.name + ' · ' + (file.size / 1024 / 1024).toLocaleString('cs-CZ',{maximumFractionDigits:1}) + ' MB';
    list.append(item);
  });
  const note = document.createElement('p');
  note.textContent = t('ui_upload_preview','Soubory jsou zatím pouze vybrané ve vašem prohlížeči.');
  const clear = document.createElement('button');
  clear.type = 'button'; clear.className = 'inline-button'; clear.textContent = t('ui_upload_clear','Zrušit výběr příloh');
  clear.addEventListener('click', () => {input.value = '';output.replaceChildren();});
  output.append(list,note,clear);
}));

})();