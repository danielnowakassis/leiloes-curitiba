# Prompts for Claude in Chrome

Some sites block automated scripts, so `update.py` can't read them on its own.
For those, paste the prompt below into **Claude in Chrome**. It gathers the
listings in your real browser and saves a file to `~/Downloads`. The next
`update.py` run picks the file up automatically.

Run these whenever you want fresher data. A weekly run is plenty for auctions.

---

## 1. Caixa (official CSV, the biggest source)

```
Go to https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp
In the state selector choose "PR" and click the button to download the list
("Próximo" / "Baixar"). If a CAPTCHA appears, stop and ask me to solve it,
then continue. The file must end up in my Downloads folder as
Lista_imoveis_PR.csv (if the browser adds " (1)" to the name, that is fine).
If the download page has moved, the direct file is
https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_PR.csv
Tell me when the file is downloaded. Do not change any other settings.
```

---

## 2. Leilão Imóvel (aggregator: www.leilaoimovel.com.br)

```
Go to https://www.leilaoimovel.com.br and search for properties in the city of
Curitiba - PR, type Apartamento (include cobertura, kitnet, studio, flat).
Use the site's own filters (Estado: PR, Cidade: Curitiba, Tipo: Apartamento).
If I am logged in, use my account normally. If a CAPTCHA appears, stop and ask me.
Go through EVERY results page. For each apartment, collect the fields below.
Open a listing's detail page only when the card lacks the street address or
the appraisal value.

OUTPUT FORMAT: build a JSON array where each item is
{
  "source": "Leilão Imóvel (<auctioneer or bank shown on the listing>)",
  "url": "<link to the listing>",
  "title": "<listing title>",
  "address": "<street, number, neighborhood, Curitiba, PR as precise as shown>",
  "neighborhood": "<bairro>",
  "city": "Curitiba", "property_type": "Apartamento",
  "area_m2": <number or null>, "bedrooms": <int or null>, "parking": <int or null>,
  "appraisal": <valor de avaliação, number or null>,
  "price": <current minimum bid / sale price, number>,
  "first_date": "YYYY-MM-DDTHH:MM or null", "first_price": <number or null>,
  "second_date": "YYYY-MM-DDTHH:MM or null", "second_price": <number or null>,
  "modality": "Judicial | Extrajudicial | Venda Direta | Licitação | ...",
  "status": "<e.g. Aberto, Em breve>", "image": "<photo URL or null>",
  "lat": <number or null>, "lon": <number or null>
}
Numbers are plain numbers (186538.56, not "R$ 186.538,56"). Do not invent
values: use null when something is not shown. Drop anything outside the city of
Curitiba (São José dos Pinhais, Colombo, Pinhais, etc. are NOT Curitiba).

SAVE: with the javascript tool, run code that creates a Blob from the JSON and
clicks a temporary <a download="leiloes-curitiba-leilaoimovel.json"> link, so the
file lands in my Downloads folder. Then tell me how many apartments you saved.
```

---

## 3. Santander Imóveis (blocks scripts)

```
Go to https://www.santanderimoveis.com.br/buscar-imoveis and filter: Estado PR,
Cidade Curitiba, Tipo Apartamento. If a CAPTCHA or "Access Denied" appears, stop
and tell me. Load ALL results (scroll / "carregar mais" / next pages).
Detail pages look like https://www.santanderimoveis.com.br/details/<id>; open one
only if the card lacks the street address or prices.
(Tip: the page loads its data from api.shi.santander.com.br/.../real_estate_properties;
if you can read that JSON response it already has address, lat/lon, prices and dates.)

OUTPUT FORMAT: a JSON array where each item is
{
  "source": "Santander Imóveis",
  "url": "<listing link>", "title": "<listing title>",
  "address": "<street, number, neighborhood, Curitiba, PR>", "neighborhood": "<bairro>",
  "city": "Curitiba", "property_type": "Apartamento",
  "area_m2": <number|null>, "bedrooms": <int|null>, "parking": <int|null>,
  "appraisal": <valor de avaliação / mercado, number|null>,
  "price": <current minimum bid or sale price, number>,
  "first_date": "YYYY-MM-DDTHH:MM|null", "first_price": <number|null>,
  "second_date": "YYYY-MM-DDTHH:MM|null", "second_price": <number|null>,
  "modality": "Leilão | Venda Direta | ...", "status": "<e.g. Ocupado/Desocupado>",
  "image": "<photo URL|null>", "lat": <number|null>, "lon": <number|null>
}
Plain numbers (186538.56, not "R$ 186.538,56"). Use null for anything not shown;
never guess. Keep only the city of Curitiba.

SAVE: with the javascript tool, create a Blob from the JSON and click a temporary
<a download="leiloes-curitiba-santander.json"> link so it lands in my Downloads
folder. Then tell me how many apartments you saved.
```

---

## 4. Itaú Imóveis (blocks scripts)

```
Go to https://www.itau.com.br/imoveis-itau and also
https://www.itau.com.br/imoveis-itau?leilao=true . Filter: Estado PR, Cidade
Curitiba, Tipo Apartamento. If a CAPTCHA or "Access Denied" appears, stop and
tell me. Go through ALL results. Itaú often hands the sale to an auctioneer
(Frazão, Biasi, ...): put the auctioneer's lot link in "url" when there is one,
otherwise the Itaú page.

OUTPUT FORMAT: a JSON array where each item is
{
  "source": "Itaú Imóveis",
  "url": "<listing or auctioneer lot link>", "title": "<listing title>",
  "address": "<street, number, neighborhood, Curitiba, PR>", "neighborhood": "<bairro>",
  "city": "Curitiba", "property_type": "Apartamento",
  "area_m2": <number|null>, "bedrooms": <int|null>, "parking": <int|null>,
  "appraisal": <valor de avaliação, number|null>,
  "price": <current minimum bid or sale price, number>,
  "first_date": "YYYY-MM-DDTHH:MM|null", "first_price": <number|null>,
  "second_date": "YYYY-MM-DDTHH:MM|null", "second_price": <number|null>,
  "modality": "Leilão | Venda Direta | ...", "status": "<e.g. Ocupado/Desocupado>",
  "image": "<photo URL|null>", "lat": null, "lon": null
}
Plain numbers. Use null for anything not shown; never guess. Keep only the city
of Curitiba.

SAVE: with the javascript tool, create a Blob from the JSON and click a temporary
<a download="leiloes-curitiba-itau.json"> link so it lands in my Downloads folder.
Then tell me how many apartments you saved.
```

---

## All in one (paste this single prompt)

```
I need you to collect apartment auction listings in the city of Curitiba-PR from
4 websites. Do them ONE AT A TIME, in the order below. Finish a site completely
(including saving its file) before opening the next one. Do not open several
sites in parallel. After each site, tell me in one line how many apartments you
saved, then continue with the next. If a site shows a CAPTCHA, "Access Denied"
or a login wall, stop and ask me to deal with it, then continue that same site.
If a site is truly unusable, say so and move on to the next one.

RULES FOR EVERY SITE
- Only apartments (also cobertura, kitnet, studio, flat) in the city of Curitiba.
  São José dos Pinhais, Colombo, Pinhais, Araucária, Almirante Tamandaré, etc.
  are NOT Curitiba: drop them.
- Go through ALL result pages ("próxima", "carregar mais", infinite scroll).
- Open a detail page only when the card lacks the street address or the prices.
- Never guess. Use null for anything not shown.
- Numbers are plain numbers: 186538.56, not "R$ 186.538,56".
- Each listing is one JSON object:
  {
    "source": "<given per site below>",
    "url": "<link to the listing>", "title": "<listing title>",
    "address": "<street, number, neighborhood, Curitiba, PR, as precise as shown>",
    "neighborhood": "<bairro>", "city": "Curitiba", "property_type": "Apartamento",
    "area_m2": <number|null>, "bedrooms": <int|null>, "parking": <int|null>,
    "appraisal": <valor de avaliação, number|null>,
    "price": <current minimum bid or sale price, number|null>,
    "first_date": "YYYY-MM-DDTHH:MM|null", "first_price": <number|null>,
    "second_date": "YYYY-MM-DDTHH:MM|null", "second_price": <number|null>,
    "modality": "Judicial | Extrajudicial | Venda Direta | Licitação | Leilão | ...",
    "status": "<e.g. Aberto, Em breve, Ocupado, Desocupado|null>",
    "image": "<photo URL|null>", "lat": <number|null>, "lon": <number|null>
  }
- SAVE each site as its own file: with the javascript tool, build a JSON array of
  that site's listings, create a Blob, and click a temporary <a download="...">
  link with the file name given below, so the file goes to my downloads folder.
  Save the file even if the site has 0 apartments (an empty array []).

SITE 1 of 4 - Caixa (skip this one if I already downloaded Lista_imoveis_PR.csv today)
  Go to https://venda-imoveis.caixa.gov.br/sistema/download-lista.asp , choose
  state "PR" and download the list. The file is Lista_imoveis_PR.csv (a CSV, not
  JSON; just download it, do not convert it). Direct link if the page moved:
  https://venda-imoveis.caixa.gov.br/listaweb/Lista_imoveis_PR.csv

SITE 2 of 4 - Santander
  source: "Santander Imóveis"   file: leiloes-curitiba-santander.json
  Go to https://www.santanderimoveis.com.br/buscar-imoveis and filter Estado PR,
  Cidade Curitiba, Tipo Apartamento. Detail pages look like
  https://www.santanderimoveis.com.br/details/<id>. Tip: the page loads its data
  from api.shi.santander.com.br/.../real_estate_properties; if you can read that
  JSON it already has address, lat/lon, prices and dates.

SITE 3 of 4 - Itaú
  source: "Itaú Imóveis"   file: leiloes-curitiba-itau.json
  Go to https://www.itau.com.br/imoveis-itau and also
  https://www.itau.com.br/imoveis-itau?leilao=true . Filter Estado PR, Cidade
  Curitiba, Tipo Apartamento. If the sale is run by an auctioneer (Frazão, Biasi,
  ...), put the auctioneer's lot link in "url"; otherwise the Itaú page.

SITE 4 of 4 - Leilão Imóvel (aggregator of many auctioneers and banks)
  source: "Leilão Imóvel (<auctioneer or bank shown on the listing>)"
  file: leiloes-curitiba-leilaoimovel.json
  Go to https://www.leilaoimovel.com.br and search Estado PR, Cidade Curitiba,
  Tipo Apartamento. If I am logged in, use my account normally. This site may
  have many results: keep going until the last page.

At the end, give me a short summary: per site, the number of apartments saved
and anything you could not collect.
```
