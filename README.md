# automator (البلجن اسمها auto)

بلجن لـ Claude Code تخلي الشغل الطويل يكمل بروحه بعد ما تمتلي الجلسة وتنضغط (compaction)، وتبعتلك تنبيه على النقال عن طريق ntfy.

## شنو تدير

- **HANDOFF.md:** ملف في المشروع، Claude يحدثه بعد كل خطوة تكمل (وين وقف، شنو الجاي).
- **قبل الضغط (PreCompact):** تطلب من Claude يحفظ في الملخص الهدف، وين وقف، والخطوة الجاية.
- **بعد الضغط (SessionStart):** تحط محتوى HANDOFF.md قدام Claude باش يحدثه ويكمل بروحه.
- **كلمة "استمر":** لما تكتبها لحالها، Claude يقرا HANDOFF.md من جديد ويكمل من آخر نقطة.
- **تشغيل وإيقاف لكل مشروع:** `/auto on` أو `/auto alerts` للتنبيهات بس، و `/auto off`. لما تكون موقفة، الـ hooks ما تديرش شي في المشروع هذا.
- **تنبيهات ntfy:** لما تنضغط الجلسة وترجع تكمل، لما يوقف Claude ويستناك، لما يحتاج موافقتك، ولما يوقف بسبب حد الاستخدام (هذي الأخيرة ما تجربتش).

## التركيب (مرة وحدة، من النقال)

1. افتح [claude.ai/customize/plugins](https://claude.ai/customize/plugins) (أو في التطبيق: Customize ثم Plugins).
2. اضغط **Add** ثم **Add marketplace**، واكتب: `SuperOZO/automator`
3. ضيف البلجن **auto** وتأكد إن المفتاح متاعها شغال. من نفس الصفحة تقدر تطفيها كلها متى تبي.
4. ابدا جلسة Claude Code جديدة. البلجن تنزل في الجلسات الجديدة بس.

## تنبيهات النقال (ntfy)

1. نزل تطبيق **ntfy** (مجاني، من Philipp Heckel): [App Store](https://apps.apple.com/us/app/ntfy/id1625396347)
2. في التطبيق اضغط **+**، اكتب اسم الـ topic متاعك (اسم صعب يتخمن، زي `automator-` وبعده حروف وأرقام عشوائية)، وخلي السيرفر `ntfy.sh`، واضغط **Subscribe**، ووافق على الإشعارات.
3. في إعدادات بيئة Claude Code السحابية (claude.ai/code ثم إعدادات الـ environment):
   - **Network access:** اختار **Limited** وزيد في **Allowed domains** السطر: `ntfy.sh`
   - **Environment variables:** زيد السطر: `AUTOMATOR_NTFY_TOPIC=اسم-الـtopic-متاعك`
4. في جلسة جديدة اكتب `/auto test`. لو وصلك تنبيه، كل شي تمام.

أي حد يعرف اسم الـ topic يقدر يقرا التنبيهات، عشان هكي التنبيه فيه اسم المشروع ونوع الحدث بس. لو تبي مقطع قصير من آخر رسالة لـ Claude، زيد `AUTOMATOR_NTFY_DETAILS=1`.

## التشغيل في أي مشروع

فيه وضعين:

- **كامل (`/auto on`):** لمشروع ما عندهش ملف تسليم. يزيد أسطر في `CLAUDE.md` مرة وحدة، ويعمل `HANDOFF.md` من قالب فيه قسم "اللي جربناه وما نفعش"، ويشغل التنبيهات.
- **تنبيهات بس (`/auto alerts`):** لمشروع عنده طريقته الخاصة زي OZO. ما يلمسش `CLAUDE.md` وما يعملش ملف تسليم. كلمة "استمر" تقرا ملف التسليم متاع المشروع.

الأوامر ما تعملش commit ولا push. لو تبي الإعداد يقعد في الجلسات الجاية، قول لـ Claude يعمل commit.

أسطر `CLAUDE.md` في الوضع الكامل:

```
<!-- automator:start -->
## Automator
- At the start of a session, read HANDOFF.md and continue from its last point.
- After every finished step, update HANDOFF.md: the next step, where you stopped, what was done, and anything tried that did not work.
- When the user types "استمر", re-read HANDOFF.md and continue from the last point.
- If a question is waiting for the owner, ask it and wait instead of continuing.
<!-- automator:end -->
```

أوامر أخرى (لو `/auto` تضارب مع أمر ثاني، اكتب `/auto:auto` بداله):

- `/auto off` يطفيها ويرجع `CLAUDE.md` زي ما كان بالضبط (يخلي ملف التسليم).
- `/auto status` يوريك الحالة.
- `/auto test` يبعت تنبيه تجربة.

## بدون ولا ملف في المستودع (مناسب لـ OZO)

في إعدادات البيئة السحابية، تحت Environment variables:

```
AUTOMATOR_MODE=alerts
AUTOMATOR_HANDOFF=docs/build/log/handover.md
AUTOMATOR_NTFY_TOPIC=اسم-الـtopic-متاعك
```

هكي ما يتحط حتى ملف في المستودع، فما تشتغلش فحوص GitHub زيادة. المتغيرات هذي تنطبق على كل مستودع يستعمل نفس البيئة، وتغلب على `/auto on` و `/auto off`.

## التنبيهات

- **رجع يكمل:** بعد الضغط التلقائي بس. بعد `/compact` اليدوي ما يوصلش، لأنك أنت اللي طلبته.
- **يستناك:** لما يوقف Claude. ما يوصلش لو في مهام شغالة في الخلفية.
- **يحتاج موافقتك:** لما يطلب إذن.
- **حد الاستخدام أو خطأ:** لما يوقف بسبب خطأ من الـ API (حد الاستخدام ما تجربش).

## ملاحظات

- **قبل الضغط:** الـ hook ما يقدرش يخلي Claude يكتب في الملف قبل الضغط. يقدر بس يوجه الملخص، والتحديث يصير بعد الضغط.
- **داخل نفس الجلسة:** بعد الضغط، ملف التسليم موجود على الجهاز وClaude يكمل بروحه.
- **جلسة جديدة:** الجلسة الجديدة تبدا من الفرع الرئيسي (main). لو HANDOFF.md والإعداد مازالوا في فرع ما اندمجش، قول للجلسة الجديدة تشتغل على الفرع هذاك.
- **ما تبنيتش:** الرجوع بروحه بعد ما يرجع حد الاستخدام (مأجل).
- **على كمبيوتر (اختياري):** في الطرفية: `claude plugin install auto --marketplace SuperOZO/automator`

## الملفات

- `.claude-plugin/plugin.json` و `.claude-plugin/marketplace.json`
- `hooks/hooks.json`
- `scripts/automator.py` (كل المنطق، Python بدون مكتبات إضافية)
- `skills/auto/SKILL.md` (الأمر `/auto`)
- `tests/run_tests.sh`
