# Pricing sources

Look these up **on the day of every run**, on the official pages only. Fill `prices.json` from what the page says now, not from memory or third-party blogs. If a page can't be reached, leave that host out and say so.

| Host | Pricing / limits page |
| --- | --- |
| Vercel | https://vercel.com/pricing · limits: https://vercel.com/docs/functions/limitations |
| Netlify | https://www.netlify.com/pricing/ |
| Cloudflare | https://www.cloudflare.com/plans/developer-platform/ |
| GitHub Pages / Actions | https://docs.github.com/pages · https://docs.github.com/billing/managing-billing-for-your-products/managing-billing-for-github-actions |
| Render | https://render.com/pricing · free tier: https://render.com/docs/free |
| Railway | https://railway.com/pricing · https://docs.railway.com/pricing/plans |
| Fly.io | https://fly.io/pricing |
| Google Cloud Run | https://cloud.google.com/run/pricing |
| Streamlit Community Cloud | https://streamlit.io/cloud |
| Hugging Face Spaces | https://huggingface.co/pricing |
| Neon | https://neon.com/pricing |
| Supabase | https://supabase.com/pricing |
| MongoDB Atlas | https://www.mongodb.com/pricing |
| Upstash | https://upstash.com/pricing/redis |
| Aiven | https://aiven.io/pricing |
| USD → INR | a live rate, e.g. https://www.xe.com/currencyconverter/convert/?From=USD&To=INR |

## prices.json

```json
{
 "checked": "YYYY-MM-DD",
 "usd_inr": {"rate": 92.4, "source": "https://www.xe.com/..."},
 "platforms": {
  "render":  {"source": "https://render.com/pricing",
              "plans": [{"name": "Free", "usd": 0, "always_on": false},
                        {"name": "Starter", "usd": 7, "always_on": true, "ram_mb": 512}]},
  "vercel":  {"source": "https://vercel.com/pricing",
              "plans": [{"name": "Hobby", "usd": 0, "always_on": true, "commercial": false},
                        {"name": "Pro", "usd": 20, "always_on": true, "per": "member"}]},
  "railway": {"source": "...", "plans": [{"name": "Hobby ($5 usage included)", "usd": 5, "always_on": true}]},
  "cloudrun": {"source": "...", "usage": {"free_requests_m": 2, "free_vcpu_s": 180000, "free_gib_s": 360000,
                                          "usd_per_vcpu_s": 0.000024, "usd_per_gib_s": 0.0000025, "usd_per_m_req": 0.40}},
  "neon":    {"source": "...", "plans": [{"name": "Free", "usd": 0}, {"name": "Launch (small app, usage-based)", "usd": 5}]}
 }
}
```

- `always_on: false` = the plan sleeps or scales to zero when idle (the report shows the catch).
- `commercial: false` = the free plan's terms rule out business use.
- Usage-based hosts (Railway, Fly.io, Neon Launch): put the **typical monthly cost of one small always-on service** the page or its calculator gives, and say in the reply that it's an estimate.
- Cloud Run: fill the `usage` block; `plan.py` estimates from traffic (assumes ~0.4 s per request, 1 vCPU, 512 MiB).

Traffic levels `plan.py` assumes: demo ≈ 5,000 requests a month, some real users ≈ 150,000, growing ≈ 2,000,000. The report states the assumption.
