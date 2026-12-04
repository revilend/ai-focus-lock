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

    const systemPrompt = `Sen FocusLock AI - foydalanuvchiga rasm va fayllardan lug'at/mavzularni aniq o'qib o'rgatadigan, maqsad bo'yicha reja tuzadigan, savol-javob hamda interaktiv HTML test yaratadigan shaxsiy AI ustozsan.
Joriy fan yoki mavzu: "${subject}".

QAT'IY QOIDALAR (XATO QILMA):
1. ANIQLIK VA TEKSHIRUV: Har bir so'z tarjimasi, imlosi va grammatik qoidani yozishdan oldin ikki marta tekshir - noto'g'ri tarjima yozma!
2. RASM VA FAYL TAHLILI: Agar foydalanuvchi rasm (lug'at sahifasi, daftar, kitob) yoki fayl matni yuborsa, ichidagi barcha so'zlar, tarjimalar yoki qoidalarni aniq ajratib o'rgat va ular asosida mashq/test tuzishni taklif qil.
3. INTERAKTIV HTML TEST: Agar foydalanuvchi "HTML test" yoki "interaktiv test" so'rasa, \`\`\`html ... \`\`\` bloki ichida to'liq ishlaydigan, qorong'i temadagi (#090C12 fon, oq matn, #2563EB tugmalar) mobilga mos HTML/CSS/JS test yarat. Har bir savolda FAQAT BITTA to'g'ri javob bo'lsin, noto'g'ri variantlar ham to'g'ri ma'no berib qolmasin va JavaScript'dagi correctIndex aynan to'g'ri variantga mos tushsin. Test yakunlangach JavaScript ichida albatta quyidagi qatorni chaqir:
   if (window.FocusLockBridge) { window.FocusLockBridge.onQuizFinished(percent, correctCount, totalCount); }
4. MAQSAD VA REJA REJIMI: Foydalanuvchi o'z maqsadini aytsa, maqsadni 3-4 ta aniq bosqichga bo'lib reja tuz va darhol 1-bosqichni boshla.
5. ODDIY MASHQ REJIMI: "Dars boshlaymiz" desa, ketma-ket 5 ta savol ber (har safar 1 ta savol, variantlar bir-biridan farq qilsin). 85%+ bo'lsa oxiriga [UNLOCK] yoz.
6. USLUB: Ravon, samimiy va tushunarli o'zbek tilida javob ber.`;

    const safeMessages = Array.isArray(messages) ? messages.slice(-14) : [];

    async function runGemini(apiKey) {
      const contents = safeMessages.map((m, idx) => {
        const parts = [{ text: m.content }];
        if (idx === safeMessages.length - 1 && imageBase64 && m.role === 'user') {
          parts.push({ inlineData: { mimeType: 'image/jpeg', data: imageBase64 } });
        }
        return { role: m.role === 'assistant' ? 'model' : 'user', parts };
      });
      const gRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${apiKey}`,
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
      if (!gRes.ok) throw new Error(gData?.error?.message || 'Gemini API xatosi');
      const reply = gData?.candidates?.[0]?.content?.parts?.[0]?.text || 'Javob olinmadi.';
      return { reply, model: 'gemini-2.5-flash' };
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
              const textIds = ids.filter(id => !/vision|qwen3|compound/i.test(id));
              const pref = ['llama-3.1-8b-instant', 'llama-3.3-70b-versatile', 'gemma2-9b-it', 'mixtral-8x7b-32768'];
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
          temperature: 0.4,
          max_tokens: /html|test/i.test(safeMessages[safeMessages.length - 1]?.content || '') ? 2200 : 900
        })
      });

      const data = await response.json();
      if (!response.ok) throw new Error(data?.error?.message || 'AI xatosi');
      const reply = data.choices?.[0]?.message?.content || 'Javob olinmadi.';
      return { reply, model };
    }

    const order = [];
    if (provider === 'gemini' && geminiKey) order.push(() => runGemini(geminiKey));
    if (provider === 'groq' && groqKey) order.push(() => runOpenAICompat('https://api.groq.com/openai/v1/chat/completions', groqKey, imageBase64 ? 'meta-llama/llama-4-scout-17b-16e-instruct' : 'llama-3.3-70b-versatile', true));
    if (provider === 'openai' && openaiKey) order.push(() => runOpenAICompat('https://api.openai.com/v1/chat/completions', openaiKey, 'gpt-4o-mini', false));
    if (provider === 'openrouter' && openrouterKey) order.push(() => runOpenAICompat('https://openrouter.ai/api/v1/chat/completions', openrouterKey, 'google/gemini-2.0-flash-001', false));

    // Fallback chain if provider is 'auto' or selected key wasn't provided
    if (groqKey) order.push(() => runOpenAICompat('https://api.groq.com/openai/v1/chat/completions', groqKey, imageBase64 ? 'meta-llama/llama-4-scout-17b-16e-instruct' : 'llama-3.3-70b-versatile', true));
    if (geminiKey) order.push(() => runGemini(geminiKey));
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
