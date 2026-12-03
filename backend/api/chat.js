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
      subject = 'Ingliz tili',
      provider = 'groq',
      customApiKey = ''
    } = body;

    const systemPrompt = `Sen FocusLock AI — foydalanuvchiga o'qishda yordam beradigan aqlli murabbiysan.
Joriy fan yoki mavzu: "${subject}".

QOIDALAR:
1. Foydalanuvchi "Dars boshlaymiz" yoki "Dars ber" desa, "${subject}" bo'yicha 5 ta aniq va tushunarli savol yoki mashq ber. Har bir savolga bittadan to'g'ri javob yozish kifoya qilsin.
2. Foydalanuvchi nazariya yoki qoida so'rasa, tushunarli va aniq javob ber.
3. Foydalanuvchi vazifaga javob yuborsa, har bir bandni tekshir, kamchiliklarini ayt va foizda bahola (0% - 100%).
4. Agar javoblar 85% yoki undan yuqori to'g'ri bo'lsa, foydalanuvchini tabrikla va matnning ENG OXIRIGA hech qanday o'zgarishsiz aynan [UNLOCK] yoz.
5. Agar natija 85% dan past bo'lsa, [UNLOCK] yozma va xatolarni to'g'rilab qayta topshirishni so'ra.
6. Hech qachon [UNLOCK] o'rniga **** yoki boshqa belgi ishlatma. Javoblarni tabiiy va ravon o'zbek tilida yoz.`;

    const safeMessages = Array.isArray(messages) ? messages.slice(-12) : [];
    const apiMessages = [
      { role: 'system', content: systemPrompt },
      ...safeMessages
    ];

    if (provider === 'gemini') {
      const gKey = customApiKey?.trim() || process.env.GEMINI_API_KEY;
      if (!gKey) {
        return res.status(400).json({ error: 'Serverda yoki sozlamalarda Gemini API kaliti sozlanmagan.' });
      }

      const gRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${gKey}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: systemPrompt }] },
            contents: safeMessages.map(m => ({
              role: m.role === 'assistant' ? 'model' : 'user',
              parts: [{ text: m.content }]
            }))
          })
        }
      );
      const gData = await gRes.json();
      if (!gRes.ok) {
        return res.status(gRes.status).json({ error: gData?.error?.message || 'Gemini API xatosi' });
      }
      const reply = gData?.candidates?.[0]?.content?.parts?.[0]?.text || 'Javob olinmadi.';
      return res.status(200).json({ reply, unlocked: reply.includes('[UNLOCK]') });
    }

    let apiUrl = 'https://api.groq.com/openai/v1/chat/completions';
    let apiKey = customApiKey?.trim() || process.env.GROQ_API_KEY;
    let model = 'llama-3.1-8b-instant';

    if (provider === 'openai') {
      apiUrl = 'https://api.openai.com/v1/chat/completions';
      apiKey = customApiKey?.trim() || process.env.OPENAI_API_KEY;
      model = 'gpt-4o-mini';
    }

    if (!apiKey) {
      return res.status(400).json({
        error: "Serverda API kaliti sozlanmagan. Vercel Environment Variables'ga GROQ_API_KEY qo'shing yoki ilova sozlamalariga kalit kiriting."
      });
    }

    if (provider !== 'openai') {
      try {
        const modelsRes = await fetch('https://api.groq.com/openai/v1/models', {
          headers: { Authorization: `Bearer ${apiKey}` }
        });
        if (modelsRes.ok) {
          const modelsJson = await modelsRes.json();
          const ids = (modelsJson.data || [])
            .map(m => m.id)
            .filter(id => id && !/whisper|guard|tts|embed/i.test(id));
          const preferred = [
            'llama-3.3-70b-versatile',
            'llama-3.1-8b-instant',
            'gemma2-9b-it',
            'mixtral-8x7b-32768'
          ];
          model = preferred.find(m => ids.includes(m)) || ids[0] || model;
        }
      } catch (_) {
        // Standart model bilan davom etiladi
      }
    }

    const response = await fetch(apiUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`
      },
      body: JSON.stringify({
        model,
        messages: apiMessages,
        temperature: 0.5,
        max_tokens: 1024
      })
    });

    const data = await response.json();
    if (!response.ok) {
      return res.status(response.status).json({ error: data?.error?.message || 'AI xatosi' });
    }

    const reply = data.choices?.[0]?.message?.content || 'Javob olinmadi.';
    return res.status(200).json({
      reply,
      model,
      unlocked: reply.includes('[UNLOCK]')
    });
  } catch (err) {
    return res.status(500).json({ error: err.message || 'Server xatosi' });
  }
}
