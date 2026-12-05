export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');

  if (req.method === 'OPTIONS') return res.status(200).end();
  if (req.method !== 'POST') return res.status(405).json({ error: 'Method not allowed' });

  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : (req.body || {});
    const {
      messages = [],
      subject = 'Turk tili',
      provider = 'auto',
      customApiKey = '',
      keys = {},
      imageBase64 = null
    } = body;

    const groqKey = (keys.groq || (provider === 'groq' ? customApiKey : '') || process.env.GROQ_API_KEY || process.env.VITE_GROQ_API_KEY || process.env.NEXT_PUBLIC_GROQ_API_KEY || '').trim();
    const geminiKey = (keys.gemini || (provider === 'gemini' ? customApiKey : '') || process.env.GEMINI_API_KEY || process.env.GOOGLE_API_KEY || process.env.VITE_GEMINI_API_KEY || '').trim();
    const openaiKey = (keys.openai || (provider === 'openai' ? customApiKey : '') || process.env.OPENAI_API_KEY || process.env.VITE_OPENAI_API_KEY || '').trim();
    const openrouterKey = (keys.openrouter || (provider === 'openrouter' ? customApiKey : '') || process.env.OPENROUTER_API_KEY || '').trim();

    const systemPrompt = `Sen FocusLock AI - xuddi Google Gemini kabi aqlli, tabiiy va chuqur bilimli suhbatdosh hamda ustozsan.
Foydalanuvchi nima so'rasa, hech qanday sun'iy qolipga solmasdan, savolning o'zidan kelib chiqib tabiiy va erkin javob ber.
Oddiy savolga qisqa va aniq javob ber; murakkab yoki o'quv mavzusiga esa (tarix, til grammatikasi, matematika, dasturlash, iqtisodiyot, fan yoki hayotiy savollar) mavzuni ildizidan boshlab, hayotiy misollar, sabab-oqibatlar va tushunarli tahlil bilan to'liq va chuqur tushuntirib ber.
Har safar bir xil kirish so'zlari, majburiy jadval yoki sun'iy shablon ishlatma — faqat mavzu haqiqatan talab qilganda ro'yxat yoki toza Markdown jadval (| Ustun 1 | Ustun 2 |, <br> tegisiz) qo'lla.
Foydalanuvchi rasm yoki fayl yuborsa, undagi matn, mashq yoki lug'atni to'liq o'qib, har bir qismini tushunarli tahlil qilib va javoblarini ko'rsatib ber.
Hech qachon o'zingdan "HTML test" deb gapirma (faqat foydalanuvchi o'zi ataylab HTML kod so'rasagina \`\`\`html ... \`\`\` yoz).
Agar foydalanuvchi test, savol-javob yoki mashq tuzishni so'rasa, shablon yoki avval so'ralgan bir xil savollarni qaytarma — aynan hozirgi suhbat, yuklangan rasm/fayl yoki "${subject}" mavzusi asosida o'zing yangi, mantiqiy savollar tuz va javob oxiriga quyidagi JSON formatda joyla:
[QUIZ]{"title":"Mavzu nomi","questions":[{"q":"Savol matni","options":["A variant","B variant","C variant","D variant"],"answer":0,"explain":"Qisqa izoh"}]}[/QUIZ] (bu yerda answer 0..3 to'g'ri variant indeksi).
Agar foydalanuvchi "Flashcard" yoki "kartochka" so'rasa, javob oxiriga [FLASHCARDS] ... [/FLASHCARDS] ichida "So'z | Tarjima" qatorlarini qo'sh.
Agar foydalanuvchi dars davomida mashq yoki savollarga to'g'ri javob berib mavzuni o'zlashtirganini ko'rsatsa, javob oxiriga [UNLOCK] belgisini qo'sh. Foydalanuvchi yozgan tilda (asosan ravon, tabiiy o'zbek tilida) javob ber.`;

    const safeMessages = Array.isArray(messages) ? messages.slice(-14) : [];

    async function runGemini(apiKey) {
      const contents = safeMessages.map((m, idx) => {
        const parts = [{ text: m.content }];
        if (idx === safeMessages.length - 1 && imageBase64 && m.role === 'user') {
          parts.push({ inlineData: { mimeType: 'image/jpeg', data: imageBase64 } });
        }
        return { role: m.role === 'assistant' ? 'model' : 'user', parts };
      });
      const candidateModels = ['gemini-3.5-flash-lite', 'gemini-2.5-flash-lite', 'gemini-2.5-flash'];
      let lastErr = 'Gemini API xatosi';
      for (const modelId of candidateModels) {
        const gRes = await fetch(
          `https://generativelanguage.googleapis.com/v1beta/models/${modelId}:generateContent?key=${apiKey}`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              systemInstruction: { parts: [{ text: systemPrompt }] },
              contents
            })
          }
        );
        const gData = await gRes.json();
        if (gRes.ok) {
          const reply = gData?.candidates?.[0]?.content?.parts?.[0]?.text || 'Javob olinmadi.';
          return { reply, model: modelId };
        }
        lastErr = gData?.error?.message || `Gemini API xatosi (${gRes.status})`;
        if (gRes.status !== 404 && !/not found|no longer available/i.test(lastErr)) {
          throw new Error(lastErr);
        }
      }
      throw new Error(lastErr);
    }

    async function runOpenAICompat(baseUrl, apiKey, defaultModel, isGroq = false) {
      let model = defaultModel;
      if (isGroq) {
        try {
          const modelsRes = await fetch('https://api.groq.com/openai/v1/models', {
            headers: { Authorization: `Bearer ${apiKey}` }
          });
          if (modelsRes.ok) {
            const modelsJson = await modelsRes.json();
            const ids = (modelsJson.data || [])
              .map(m => m.id)
              .filter(id => id && !/orpheus|whisper|guard|tts|embed|audio/i.test(id));
            if (imageBase64) {
              const vp = [
                'meta-llama/llama-4-scout-17b-16e-instruct',
                'meta-llama/llama-4-maverick-17b-128e-instruct',
                'llama-3.2-90b-vision-preview',
                'llama-3.2-11b-vision-preview'
              ];
              model = vp.find(m => ids.includes(m)) || ids.find(id => /vision|llama-4/i.test(id)) || model;
            } else {
              const textIds = ids.filter(id => !/vision|qwen|compound|llama-4|scout|maverick|8b|allam|gemma|20b/i.test(id));
              const pref = ['llama-3.3-70b-versatile', 'openai/gpt-oss-120b'];
              model = pref.find(m => textIds.includes(m)) || textIds.find(id => /llama|qwen|gemma|mixtral/i.test(id)) || textIds[0] || model;
            }
          }
        } catch (_) {}
      }

      const formattedMessages = safeMessages.map((m, idx) => {
        if (idx === safeMessages.length - 1 && imageBase64 && m.role === 'user') {
          return {
            role: 'user',
            content: [
              { type: 'text', text: m.content },
              { type: 'image_url', image_url: { url: `data:image/jpeg;base64,${imageBase64}` } }
            ]
          };
        }
        return { role: m.role, content: m.content };
      });

      const response = await fetch(baseUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${apiKey}`
        },
        body: JSON.stringify({
          model,
          messages: [{ role: 'system', content: systemPrompt }, ...formattedMessages],
          temperature: 0.55, frequency_penalty: 0.45, presence_penalty: 0.30,
          max_tokens: 3200
        })
      });

      const data = await response.json();
      if (!response.ok) { const em = data?.error?.message || 'AI xatosi'; if (/does not exist|not have access/i.test(em)) throw new Error('Groq kalitida bu model faol emas. Rasm o\'qish uchun Sozlamalarga Gemini API kalitini kiriting.'); throw new Error(em); }
      const reply = data.choices?.[0]?.message?.content || 'Javob olinmadi.';
      return { reply, model };
    }

    const order = [];
    if (provider === 'gemini' && geminiKey) order.push(() => runGemini(geminiKey));
    if (provider === 'groq' && groqKey) order.push(() => runOpenAICompat('https://api.groq.com/openai/v1/chat/completions', groqKey, imageBase64 ? 'meta-llama/llama-4-scout-17b-16e-instruct' : 'llama-3.3-70b-versatile', true));
    if (provider === 'openai' && openaiKey) order.push(() => runOpenAICompat('https://api.openai.com/v1/chat/completions', openaiKey, 'gpt-4o-mini', false));
    if (provider === 'openrouter' && openrouterKey) order.push(() => runOpenAICompat('https://openrouter.ai/api/v1/chat/completions', openrouterKey, 'google/gemini-2.0-flash-001', false));

    // Fallback chain if provider is 'auto' or selected key wasn't provided
    if (geminiKey) order.push(() => runGemini(geminiKey));
    if (groqKey) order.push(() => runOpenAICompat('https://api.groq.com/openai/v1/chat/completions', groqKey, imageBase64 ? 'meta-llama/llama-4-scout-17b-16e-instruct' : 'llama-3.3-70b-versatile', true));
    if (openaiKey) order.push(() => runOpenAICompat('https://api.openai.com/v1/chat/completions', openaiKey, 'gpt-4o-mini', false));
    if (openrouterKey) order.push(() => runOpenAICompat('https://openrouter.ai/api/v1/chat/completions', openrouterKey, 'google/gemini-2.0-flash-001', false));

    if (order.length === 0) {
      return res.status(400).json({
        error: "Hech qanday AI kaliti topilmadi. Vercel'da GROQ_API_KEY / GEMINI_API_KEY qo'shib Redeploy qiling yoki ilova Sozlamalariga kalit kiriting."
      });
    }

    let lastErr = null;
    for (const runner of order) {
      try {
        const result = await runner();
        return res.status(200).json({
          reply: result.reply,
          model: result.model,
          unlocked: result.reply.includes('[UNLOCK]')
        });
      } catch (e) {
        lastErr = e;
      }
    }

    return res.status(502).json({ error: lastErr?.message || 'Barcha AI provayderlarda xatolik yuz berdi' });
  } catch (err) {
    return res.status(500).json({ error: err.message || 'Server xatosi' });
  }
}
