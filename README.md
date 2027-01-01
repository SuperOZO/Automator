# automator (البلجن اسمها auto)

بلجن لـ Claude Code مخصصة لمشروع OZO: لما يكمل Claude جزء من الخطة ويبعت ملخص الجزء، تخليه يبدا الجزء اللي بعده طول، بدون ما تكتب أنت شي. وتخليه يوقف لما يحتاجك.

ما فيهاش تنبيهات، وما تكتبش حتى ملف في مستودع OZO.

## شنو تدير

- **بعد ملخص الجزء (Built / Next):** توقف الإيقاف وتقول لـ Claude يبدا الجزء الجاي من `docs/build/log/handover.md` والخطة، زي ما يقول CLAUDE.md متاع OZO في 0ب.1.
- **توقف وتخليه يستناك لما:**
  - الرسالة فيها `[auto:wait]` أو `[auto:done]`.
  - الرسالة تنتهي بسؤال.
  - Claude بعت ملخص الجلسة (فيه "Why you stopped" أو "I need from you").
  - ملخص الجزء يقول إن الجاي "none".
  - في مهام شغالة في الخلفية.
  - ما فيش commit جديد من آخر مرة كمل فيها، يعني ما تقدمش.
  - وصل لحد المرات ورا بعض بدون رسالة منك (6 مرات، وتقدر تغيره).
- **أول الجلسة وبعد الضغط و`/clear`:** تعطي Claude سطرين يشرحوا القواعد هذي. ملف التسليم نفسه يعرضه OZO بروحه.
- **كلمة "استمر":** Claude يقرا ملف التسليم متاع OZO والخطة ويكمل.
- **رسالتك:** أي رسالة تكتبها ترجع العداد للصفر.

## التركيب (مرة وحدة، من النقال)

1. افتح [claude.ai/customize/plugins](https://claude.ai/customize/plugins).
2. اضغط **Add** ثم **Add marketplace** واكتب `SuperOZO/automator`.
3. ضيف البلجن **auto** وخلي المفتاح متاعها شغال.
4. في إعدادات البيئة السحابية متاع OZO، تحت Environment variables، زيد:

```
AUTOMATOR_MODE=on
```

وبس. من الصفحة نفسها تقدر تطفي البلجن كلها متى تبي.

## الأوامر

- `/auto on` و `/auto off`: تشغيل وإيقاف في الجلسة هذي بس. يتحفظ داخل `.git`، فما فيش commit، ويغلب على `AUTOMATOR_MODE`.
- `/auto status`: يوريك الحالة.
- لو `/auto` تضارب مع أمر ثاني، اكتب `/auto:auto` بداله.

## إعدادات اختيارية (متغيرات البيئة)

- `AUTOMATOR_MAX_PARTS=6`: كم مرة ورا بعض يكمل بروحه.
- `AUTOMATOR_HANDOFF=docs/build/log/handover.md`: مسار ملف التسليم، وهذا هو المسار الافتراضي.
- `AUTOMATOR_CONTINUE=part`: يكمل بعد ملخص الجزء بس. لو حطيته `any` يكمل بعد أي إيقاف ما فيهوش علامة انتظار.

## ملاحظات

- Claude Code عنده حد متاعه: لو الـ hook وقف الإيقاف 8 مرات ورا بعض بدون ولا أداة بينهم، يخلي Claude يوقف.
- التجربة الحقيقية في جلسة سحابية ما تمتش لين توا.

## الملفات

- `.claude-plugin/plugin.json` و `.claude-plugin/marketplace.json`
- `hooks/hooks.json`: SessionStart و UserPromptSubmit و Stop
- `scripts/automator.py`: كل المنطق، Python بدون مكتبات إضافية
- `skills/auto/SKILL.md`: الأمر `/auto`
- `tests/run_tests.sh`: اختبارات على نسخة وهمية من ترتيب OZO
