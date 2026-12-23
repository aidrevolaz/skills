# Спецификация товарных данных

Сверено со справкой Google 23.12.2026. Общая страница:
https://support.google.com/merchants/answer/7052112?hl=ru
(вторая половина страницы читалась в пересказе; строки с пометкой ~ перепроверь перед внедрением).

## Обязательные для всех товаров

| Атрибут | Требования |
|---|---|
| `id` | до 50 символов, уникальный, постоянный |
| `title` | до 150 символов, без рекламных призывов |
| `description` | до 5000 символов, простой текст |
| `link` | http/https, страница этого товара на подтверждённом домене |
| `image_link` | URL до 2000 символов |
| `availability` | `in_stock`, `out_of_stock`, `preorder`, `backorder` |
| `price` | `3500.00 RUB`: точка, код валюты; больше 0; с НДС (кроме США и Канады) |

## Идентификаторы

- `gtin` (/answer/6324461): 8, 12, 13 или 14 цифр с верной контрольной. Сомневаешься – не передавай.
- `mpn` (/answer/6324482): до 70 символов. Нужен, если нет GTIN; для товаров на заказ необязателен.
- `brand` (/answer/6324351): до 70 символов. Если магазин сам делает товар, бренд – название магазина.
- `identifier_exists` (/answer/6324478): `no` – когда нет ни GTIN, ни MPN, ни бренда.

Для товаров собственного изготовления (букеты, торты, хендмейд) Google рекомендует `brand` =
название магазина и `mpn` = собственный постоянный артикул **вместо** `identifier_exists = no`.
Вместе `brand` и `no` противоречат друг другу. Артикул должен быть настоящим внутренним номером
товара. Чужим товарам на перепродажу свой бренд и артикул не приписывай.

## По условию

- `availability_date`: для `preorder` и `backorder`; ISO 8601, до года вперёд, дата видна и на странице.
- `condition`: обязателен для `used` и `refurbished`; для новых необязателен.
- `item_group_id` (/answer/6324507): до 50 символов, для вариантов одного товара (размер, цвет).
- `shipping` (/answer/6324484): обязателен в списке из 30 стран, России в нём нет. Google советует
  настраивать доставку в аккаунте, а атрибут оставлять для исключений. Внутри: `country`, `price`,
  при нескольких вариантах `service`.
- `age_group`, `gender`, `color`, `size` ~: одежда в BR, FR, DE, JP, UK, US.
- `adult` ~: товары для взрослых.

## Необязательные

- `sale_price`: ниже `price`, передаётся вместе с ней. `sale_price_effective_date`: начало/конец через `/`.
- `google_product_category` (/answer/6324436): числовой ID или полный путь, что-то одно. Список:
  https://www.google.com/basepages/producttype/taxonomy-with-ids.en-US.txt
- `product_type` (/answer/6324406): до 750 символов, уровни через ` > `.
- `additional_image_link`: до 10.
- `short_title` (/answer/11551083): до 150, лучше до 65; для Demand Gen и Performance Max.
- `custom_label_0`–`custom_label_4` ~: до 100 символов, для кампаний.

Категории для цветов и подарков: 2899 Fresh Cut Flowers, 984 Plants > Flowers (растения), 6936 Dried
Flowers, 2587 Balloons, 6311 Balloon Kits.

## Фото

https://support.google.com/merchants/answer/12472547
- Минимум 500×500 px, для всех товаров обязателен с 31.01.2027. Рекомендуется от 1500×1500.
- До 64 Мп и 16 МБ. JPEG, PNG, WebP, GIF, BMP, TIFF; расширение совпадает с форматом.
- Без текста, рамок, водяных знаков и заглушек. Товар занимает 75–90% кадра.
- У сгенерированных ИИ фото сохраняй метаданные IPTC DigitalSourceType.

## Файл

https://support.google.com/merchants/answer/12631822
XML (RSS 2.0, Atom 1.0), TXT с табуляцией, TSV; до 4 ГБ; UTF-8 или UTF-16; можно .gz, .zip, .bz2.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>
<title>Магазин</title><link>https://site.ru</link><description>Товары</description>
<item>
  <g:id>125</g:id>
  <title>Букет из 15 роз Джумилия</title>
  <description>Состав и описание</description>
  <link>https://site.ru/buket-15-roz</link>
  <g:image_link>https://site.ru/img/125.jpg</g:image_link>
  <g:availability>in_stock</g:availability>
  <g:price>3500.00 RUB</g:price>
  <g:brand>Магазин</g:brand>
  <g:mpn>FB-125</g:mpn>
  <g:google_product_category>2899</g:google_product_category>
  <g:product_type>Букеты &gt; Розы</g:product_type>
</item>
</channel></rss>
```
