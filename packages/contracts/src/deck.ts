import { z } from 'zod'

/**
 * Контракт спеки колоды (CC-04, генеративный движок).
 *
 * Слайд — это НЕ макет-шаблон, а список блоков на сетке 12 колонок. Композитор (LLM)
 * раскладывает ДОСЛОВНЫЙ текст сотрудника по блокам и решает визуальную форму
 * (доминанта / воздух / ритм), но не выбирает RGB — только семантическую цветовую роль.
 * Дизайн-код (типографика, воздух, доминанта, акценты) гарантирует движок проверками,
 * роняющими сборку, а не эта схема. Схема лишь фиксирует ФОРМУ спеки: строгая
 * (additionalProperties:false), одинаково парсится здесь (Zod) и в Python (jsonschema).
 *
 * Тот же контракт заморожен в services/deck/schema/spec.schema.json (Draft 2020-12).
 * При правке ОБА держать синхронными — иначе композитор и движок разойдутся.
 */

// Фон слайда — брендовая роль, не цвет. Движок резолвит в RGB (WHITE/CHALK/CHARCOAL).
// CC-10: light — основной, chalk — вторичный, dark — редкий драматичный (финал/CTA).
// Роль `accent` (сплошной зелёный слайд) ВЫПИЛЕНА: брендбук верстается светло, зелёный —
// точечный акцент, не обои. Запрещённого значения в контракте не существует.
export const deckBackgroundSchema = z.enum(['dark', 'light', 'chalk'])

// Вертикальная привязка потока блоков внутри слота: от верхнего поля, по центру или
// от нижнего края (CC-12: `bottom` нужен слайду-разделу — контент прижат к низу).
export const deckAnchorSchema = z.enum(['top', 'center', 'bottom'])

// КОМПОЗИЦИОННЫЙ АРХЕТИП слайда (CC-12). Это НЕ бланк с дырками: архетип задаёт только
// ГЕОМЕТРИЮ ЗОН, содержимое любое. Координат в контракте нет — их разворачивает движок
// из закрытого реестра (engine/layout.py), поэтому композитор не может ни выдумать
// координату, ни поехать сеткой. Нет поля — сегодняшний вертикальный поток.
export const deckArchetypeSchema = z.enum([
  'flow',            // одноколоночный поток (по умолчанию)
  'hero',            // асимметричный герой: широкий заголовок, узкое тело
  'split',           // контент / медиа-зона напротив
  'panel',           // split + плита в обрез под одной половиной
  'kpi-band',        // три полосы: заголовок / ряд цифр / подвал
  'backdrop-number', // гигантская бледная цифра-подложка + контент поверх
  'full-number',     // цифра-герой во весь слайд
  'board',           // заголовок сверху, широкий скриншот во всю ширину под ним
])

// Именованные зоны архетипа, куда кладётся блок. Декоративные зоны (плита, глиф) сюда
// НЕ входят: блок спеки всегда контент, пометить свой текст подложкой нельзя.
export const deckSlotSchema = z.enum(['main', 'aside', 'head', 'kpi', 'foot', 'media'])

// Узкие параметры архетипа. `ratio` — ЗАКРЫТЫЙ набор: доля разделителя это дизайн-решение,
// а не ручка с плавным значением.
export const deckLayoutParamsSchema = z.strictObject({
  side: z.enum(['left', 'right']).optional(),
  ratio: z.union([z.literal(40), z.literal(45), z.literal(50)]).optional(),
  fill: z.enum(['chalk', 'dark']).optional(),
  glyph: z.string().min(1).max(3).optional(),
  // Знак-паттерн: `bleed` — крупный в обрез (титул), `corner` — небольшой в углу (раздел).
  mark: z.enum(['none', 'corner', 'bleed']).optional(),
})

// Цветовая РОЛЬ текста/акцента. LLM говорит роль — движок выбирает RGB под фон:
// strong — доминанта, body — основной, muted — приглушённый, accent — салат (тёмный фон)
// или тёмно-зелёный eyebrow (светлый), on-accent — текст на акцентной плашке.
export const deckColorRoleSchema = z.enum(['strong', 'body', 'muted', 'accent', 'on-accent'])

// Роли типошкалы по типам блоков (см. engine/brand.py TYPE).
// CC-13 Ф2: кегль ПОДБИРАЕТ ДВИЖОК замером — самая крупная роль, при которой блок влезает
// и держит доминанту. Живые прогоны показали, что все отказы композитора были
// арифметическими: «крупный заголовок в три строки» — самый частый класс. Роль осталась
// опциональной: заданное значение уважается, но модель его не присылает.
export const headingRoleSchema = z.enum(['hero', 'display', 'h1', 'h2', 'h3'])
export const textRoleSchema = z.enum(['lead', 'body', 'small'])
export const numberRoleSchema = z.enum(['hero', 'display'])
export const listRoleSchema = z.enum(['body', 'lead'])

export const imageModeSchema = z.enum(['contain', 'cover'])
export const imageRegionSchema = z.enum(['flow', 'right', 'full'])

// Место блока на сетке + отступ перед ним. Всё опционально: у движка есть дефолты
// (col 0, ширина по контенту, gap 0). col — 0-11, span — 1-12, gap — px ≥ 0.
// CC-12: `col`/`span` ЛОКАЛЬНЫ к слоту (в `flow` — как раньше, к рабочей области).
// Запрещать их вне flow нельзя: `span` стоит почти в половине реальных блоков — запрет
// превратил бы главную привычку модели в самый частый класс схемных ошибок.
const gridFields = {
  col: z.number().int().min(0).max(11).optional(),
  span: z.number().int().min(1).max(12).optional(),
  gap: z.number().min(0).optional(),
  slot: deckSlotSchema.optional(),
}
const colorField = { color: deckColorRoleSchema.optional() }

// Абзац(ы) текста: одна строка или список абзацев.
const paragraphContent = z.union([z.string(), z.array(z.string()).min(1)])

export const eyebrowBlockSchema = z.strictObject({
  type: z.literal('eyebrow'),
  text: z.string(),
  ...gridFields,
  ...colorField,
})

export const headingBlockSchema = z.strictObject({
  type: z.literal('heading'),
  role: headingRoleSchema.optional(),
  text: z.string(),
  // CC-10: акцент-слово — ПОДСТРОКА text, которую движок рисует Core Sans M Light Italic
  // зелёным (фирменный «курсивный» контраст). Слова автора не меняются — только начертание;
  // движок проверяет accent ⊂ text и роняет сборку при несовпадении.
  accent: z.string().min(1).optional(),
  ...gridFields,
  ...colorField,
})

export const textBlockSchema = z.strictObject({
  type: z.literal('text'),
  role: textRoleSchema.optional(),
  content: paragraphContent,
  ...gridFields,
  ...colorField,
})

export const numberBlockSchema = z.strictObject({
  type: z.literal('number'),
  role: numberRoleSchema.optional(),
  text: z.string(),
  ...gridFields,
  ...colorField,
})

export const ruleBlockSchema = z.strictObject({
  type: z.literal('rule'),
  width: z.number().positive().optional(),
  ...gridFields,
  ...colorField,
})

export const listBlockSchema = z.strictObject({
  type: z.literal('list'),
  role: listRoleSchema.optional(),
  items: z.array(z.string()).min(1),
  ...gridFields,
  ...colorField,
})

export const stepItemSchema = z.strictObject({
  num: z.string(),
  text: z.string(),
})

export const stepsBlockSchema = z.strictObject({
  type: z.literal('steps'),
  items: z.array(stepItemSchema).min(1),
  ...gridFields,
  ...colorField,
})

export const cardBlockSchema = z.strictObject({
  type: z.literal('card'),
  paras: z.array(z.string()).min(1),
  role: textRoleSchema.optional(),
  ...gridFields,
  ...colorField,
})

// Компактная labeled-строка: `label` (метка, рисуется eyebrow-ролью — маленькая,
// приглушённая) + `text` (small). Для служебных полей повторяющегося блока (Цель /
// Продукт / Проверка), чтобы они были ПОДЧИНЕНЫ доминанте, а не четырьмя равными абзацами.
export const fieldItemSchema = z.strictObject({
  label: z.string(),
  text: z.string(),
})

export const fieldsBlockSchema = z.strictObject({
  type: z.literal('fields'),
  items: z.array(fieldItemSchema).min(1),
  ...gridFields,
  ...colorField,
})

export const imageBlockSchema = z.strictObject({
  type: z.literal('image'),
  source: z.string().min(1),
  mode: imageModeSchema,
  focus: z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)]).optional(),
  height: z.number().positive().optional(),
  bleed: z.boolean().optional(),
  region: imageRegionSchema.optional(),
  ...gridFields,
})

// KPI-ряд (CC-10): 2-4 крупные цифры в строку, под каждой — подпись (eyebrow-стилем).
// Статистика — рядом героев, а не одинокая цифра. Движок: равные колонки по замеру самой
// широкой цифры; перенос значения (`₽`/`млн` на второй строке) РОНЯЕТ сборку — это проверка,
// не пожелание. value и label — слова автора (дословность), value форматирует numfmt.
export const kpiItemSchema = z.strictObject({
  value: z.string().min(1),
  label: z.string().min(1),
  // CC-13 Ф2: ГЛАВНОЕ число ряда. Ряд одинаковых цифр глаз читает как таблицу и не
  // запоминает ни одной. Какое из них важнее для нарратива, знает только тот, кто читал
  // весь текст автора, — поэтому решение остаётся у модели, а не у движка.
  color: deckColorRoleSchema.optional(),
})

export const kpiRowBlockSchema = z.strictObject({
  type: z.literal('kpi_row'),
  items: z.array(kpiItemSchema).min(2).max(4),
  ...gridFields,
  ...colorField,
})

// Приложенный СКРИНШОТ как вставка-доказательство (CC-06). В отличие от `image`
// (фон/фото объекта в дизайн-коде), `shot` — чужая картинка (дашборд, CRM) в НЕЙТРАЛЬНОЙ
// рамке-пруфе: тонкий контур (не бренд-цвет), скрин `contain` внутри, подпись снизу.
// Дизайн-код держит ТЕКСТ слайда, скрин живёт в своей зоне. `source` — ключ/имя картинки,
// `caption` — подпись под рамкой, `region` — где рамка (правая зона / на вылет / в потоке),
// `height` — фикс высоты рамки (px). Цветовой роли нет: рамка всегда нейтральная.
export const shotBlockSchema = z.strictObject({
  type: z.literal('shot'),
  source: z.string().min(1),
  caption: z.string().optional(),
  region: imageRegionSchema.optional(),
  height: z.number().positive().optional(),
  ...gridFields,
})

// Волосяная линия-разделитель (CC-12): тонкая линия CHALK_LINE во всю ширину слота.
// Без неё подвал kpi-band не отделяется от ряда цифр — в ручном ряду B это делает
// именно линия, а не отступ.
export const hairlineBlockSchema = z.strictObject({
  type: z.literal('hairline'),
  ...gridFields,
})

// Кнопка-плашка призыва к действию (CC-12): салатовая плашка с текстом внутри.
// `text` — СЛОВА АВТОРА, поэтому блок обязан быть заведён во всех обходчиках
// (дословность, типографика чисел, раскладка скринов, ремонт).
export const ctaBlockSchema = z.strictObject({
  type: z.literal('cta'),
  text: z.string().min(1),
  ...gridFields,
})

export const deckBlockSchema = z.discriminatedUnion('type', [
  eyebrowBlockSchema,
  headingBlockSchema,
  textBlockSchema,
  numberBlockSchema,
  ruleBlockSchema,
  listBlockSchema,
  stepsBlockSchema,
  cardBlockSchema,
  fieldsBlockSchema,
  imageBlockSchema,
  shotBlockSchema,
  kpiRowBlockSchema,
  hairlineBlockSchema,
  ctaBlockSchema,
])

export const deckSlideSchema = z.strictObject({
  // CC-13 Ф2, ГРАНИЦА: форму задаёт движок, модель — смысл. `bg` и `anchor` больше не
  // приходят от композитора: ритм фонов это правило КОЛОДЫ (тёмный слайд — драматический
  // ресурс, его нельзя выбрать, глядя на один слайд), привязку диктует архетип. Поля
  // остались опциональными ради замороженных спек — движок значение уважает, но не ждёт.
  bg: deckBackgroundSchema.optional(),
  anchor: deckAnchorSchema.optional(),
  // CC-10: деликатный знак-паттерн (бледный фирменный знак в углу) — фон-текстура
  // слайда-раздела/титула вместо сплошной заливки. Позицию/размер/бледность решает движок.
  mark: z.boolean().optional(),
  // CC-12: композиционный архетип и его узкие параметры. Нет поля — `flow`, то есть
  // сегодняшняя раскладка: старые спеки (в том числе лежащие в БД `pendingLayout`)
  // остаются валидными и рендерятся ровно как раньше.
  layout: deckArchetypeSchema.optional(),
  params: deckLayoutParamsSchema.optional(),
  blocks: z.array(deckBlockSchema).min(1),
})

// Совместимость «архетип -> его слоты». Экспортируется как ДАННЫЕ, а не как комментарий:
// зеркалится тестом-паритетом с engine/layout.py и JSON Schema, чтобы три копии реестра
// не разъехались молча.
export const ARCHETYPE_SLOTS: Record<DeckArchetype, DeckSlot[]> = {
  flow: ['main'],
  hero: ['main'],
  split: ['main', 'aside'],
  panel: ['main', 'aside'],
  'kpi-band': ['head', 'kpi', 'foot'],
  'backdrop-number': ['main'],
  'full-number': ['main'],
  board: ['head', 'media'],
}

export const deckSpecSchema = z.strictObject({
  slides: z.array(deckSlideSchema).min(1),
})

export type DeckBackground = z.infer<typeof deckBackgroundSchema>
export type DeckAnchor = z.infer<typeof deckAnchorSchema>
export type DeckArchetype = z.infer<typeof deckArchetypeSchema>
export type DeckSlot = z.infer<typeof deckSlotSchema>
export type DeckLayoutParams = z.infer<typeof deckLayoutParamsSchema>
export type DeckColorRole = z.infer<typeof deckColorRoleSchema>
export type HeadingRole = z.infer<typeof headingRoleSchema>
export type TextRole = z.infer<typeof textRoleSchema>
export type NumberRole = z.infer<typeof numberRoleSchema>
export type ListRole = z.infer<typeof listRoleSchema>
export type ImageMode = z.infer<typeof imageModeSchema>
export type ImageRegion = z.infer<typeof imageRegionSchema>
export type EyebrowBlock = z.infer<typeof eyebrowBlockSchema>
export type HeadingBlock = z.infer<typeof headingBlockSchema>
export type TextBlock = z.infer<typeof textBlockSchema>
export type NumberBlock = z.infer<typeof numberBlockSchema>
export type RuleBlock = z.infer<typeof ruleBlockSchema>
export type ListBlock = z.infer<typeof listBlockSchema>
export type StepItem = z.infer<typeof stepItemSchema>
export type StepsBlock = z.infer<typeof stepsBlockSchema>
export type CardBlock = z.infer<typeof cardBlockSchema>
export type FieldItem = z.infer<typeof fieldItemSchema>
export type FieldsBlock = z.infer<typeof fieldsBlockSchema>
export type ImageBlock = z.infer<typeof imageBlockSchema>
export type ShotBlock = z.infer<typeof shotBlockSchema>
export type KpiItem = z.infer<typeof kpiItemSchema>
export type KpiRowBlock = z.infer<typeof kpiRowBlockSchema>
export type DeckBlock = z.infer<typeof deckBlockSchema>
export type DeckSlide = z.infer<typeof deckSlideSchema>
export type DeckSpec = z.infer<typeof deckSpecSchema>
