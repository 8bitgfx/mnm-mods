// Will it fit on the card? An estimate from the shapes of a transformer, or a line through peaks that were measured. Pure maths.
// Weights, states and KV cache follow from shapes. What training keeps for the backward pass was fitted to 9 measured runs of Llama-like models (transformers, torch 2.8,
// 512 and 1024 wide): 19 + 12 * ffn / (4 * hidden) numbers for each token, hidden unit and layer. That is more than the 17 of Korthikanti et al. 2022 for GPT-2-like
// layers, because of RMSNorm in fp32, rotary positions and the gated MLP. No attention matrix: SDPA doesn't keep it. The check on other shapes is in playbooks/limits.md.
import { stop } from "./store.mjs";

const GB = 1024 ** 3;
export const BYTES = { fp32: 4, fp16: 2, bf16: 2, int8: 1, q8: 1.06, q6: 0.82, q5: 0.71, q4: 0.61, nf4: 0.55 }; // q*: the usual GGUF K_M files with their scales; nf4: bitsandbytes with double quantization, embeddings apart
const STATES = { adamw: 8, adam: 8, adamw8bit: 2, sgd: 0, momentum: 4, adafactor: 0.1, lion: 4 }; // bytes for each trained number in fp32 states; adamw8bit holds its two bytes whatever the weights are
const CONTEXT = 0.45; // GB that CUDA itself takes for one process, which torch doesn't count

/** The shape from a Hugging Face config.json, or guessed from the number of parameters as a Llama-like model. */
export function shapeOf(c) {
  if (c.config) {
    const j = c.config.text_config ?? c.config, hidden = j.hidden_size ?? j.n_embd ?? j.d_model, layers = j.num_hidden_layers ?? j.n_layer ?? j.num_layers, heads = j.num_attention_heads ?? j.n_head ?? j.num_heads, vocab = j.vocab_size;
    if (![hidden, layers, heads, vocab].every((x) => x > 0)) stop("This config.json has no hidden_size, num_hidden_layers, num_attention_heads or vocab_size, so it isn't a transformer this tool knows. Use --params, or --peaks with two measured runs");
    const kv = j.num_key_value_heads ?? heads, head = j.head_dim ?? hidden / heads, gpt2 = j.n_embd !== undefined || j.model_type === "gpt2", ffn = j.intermediate_size ?? j.n_inner ?? 4 * hidden, tied = j.tie_word_embeddings ?? gpt2;
    const experts = j.num_local_experts ?? j.num_experts ?? 1;
    const each = gpt2 ? 4 * hidden * hidden + 4 * hidden + 2 * hidden * ffn + hidden + ffn + 4 * hidden : hidden * head * (heads + 2 * kv) + head * heads * hidden + 3 * hidden * ffn * experts + (experts > 1 ? hidden * experts : 0) + 2 * hidden;
    const params = vocab * hidden * (tied ? 1 : 2) + layers * each + (gpt2 ? (j.n_positions ?? 1024) * hidden + 2 * hidden : hidden);
    return { params, hidden, layers, heads, kv, head, vocab, ffn, guessed: false };
  }
  const params = c.params, hidden = c.hidden ?? Math.max(64, Math.round(Math.cbrt((params * 128) / 13.3) / 64) * 64), layers = c.layers ?? Math.max(1, Math.round(params / (13.3 * hidden * hidden))), head = 128 > hidden ? hidden : 128;
  const heads = c.heads ?? Math.max(1, Math.round(hidden / head));
  return { params, hidden, layers, heads, kv: c.kvHeads ?? heads, head: hidden / heads, vocab: c.vocab ?? 32000, ffn: c.ffn ?? 4 * hidden, guessed: !c.hidden || !c.layers };
}

/** "7b", "350M" or a number. */
export function countOf(text) {
  const m = /^(\d+(?:\.\d+)?)\s*([kmb]?)$/i.exec(String(text));
  return m ? Number(m[1]) * { "": 1, k: 1e3, m: 1e6, b: 1e9 }[m[2].toLowerCase()] : stop(`"${text}" is no number of parameters, like 7b or 350m`);
}

/** `mode`: "infer", "train" or "lora". `dtype`: how the weights are held. `amp`: weights in fp32 with autocast to 16 bit. Returns parts in GB and the range of the sum. */
export function estimate({ mode = "infer", shape: s, dtype = "bf16", amp = false, batch = 1, context = 2048, optimizer = "adamw", checkpointing = false, rank = 16, targets = 4 }) {
  if (!BYTES[dtype]) stop(`--dtype is one of ${Object.keys(BYTES).join(", ")}`);
  if (!(optimizer in STATES)) stop(`--optimizer is one of ${Object.keys(STATES).join(", ")}`);
  if (mode === "train" && BYTES[dtype] < 2) stop(`Weights in ${dtype} can't be trained as a whole. Use --mode lora, or bf16`);
  const held = amp ? 4 : BYTES[dtype], computed = held === 4 && !amp ? 4 : 2, tokens = batch * context, parts = { weights: (s.params * held) / GB }, says = [];
  if (mode === "infer") {
    parts["KV cache"] = (2 * s.layers * s.kv * s.head * tokens * computed) / GB;
    parts["working memory"] = (tokens * s.hidden * 24 + batch * s.vocab * 8) / GB;
    says.push(`the cache is ${computed * 8} bit and as long as the whole context`);
  } else {
    const trained = mode === "lora" ? 2 * rank * s.hidden * targets * s.layers : s.params, wide = mode === "lora" ? 4 : held;
    const keeps = computed * tokens * s.hidden * (19 + (3 * s.ffn) / s.hidden), activations = checkpointing ? 2 * tokens * s.hidden * s.layers * computed + keeps * 1.1 : keeps * s.layers;
    const logits = tokens * s.vocab * (computed + 9); // the output, its fp32 copies for the loss, and the gradient
    const states = (trained * STATES[optimizer] * (optimizer === "adamw8bit" ? 4 : wide)) / 4, grads = trained * wide;
    if (mode === "lora") parts.adapters = (trained * wide) / GB;
    parts["optimizer states"] = states / GB;
    // The two peaks aren't at the same time: activations are gone when the last gradients are there. The optimizer then takes about one more copy.
    const forward = activations + logits + (amp ? s.params * 2 : 0) + (mode === "lora" ? 0 : 0.1 * grads), step = 2 * grads;
    parts[forward > step ? "activations and logits" : "gradients and the optimizer's step"] = Math.max(forward, step) / GB;
    says.push("attention is flash or SDPA, so no attention matrix is kept", checkpointing ? "gradient checkpointing for every layer" : "no gradient checkpointing", `${optimizer}${mode === "lora" ? `, rank ${rank} on ${targets} matrices in each layer` : ""}`);
  }
  if (amp) says.push("weights stay fp32 and autocast computes in 16 bit");
  if (s.guessed) says.push(`the shape was guessed as Llama-like: ${s.layers} layers of ${s.hidden}. Give --config for a better answer`);
  const torch = Object.values(parts).reduce((a, b) => a + b, 0), fixed = parts.weights + (parts["optimizer states"] ?? 0) + (parts["KV cache"] ?? 0);
  parts["CUDA itself"] = CONTEXT;
  // What comes from shapes is sure; the rest differs between models and libraries, and the allocator leaves gaps.
  const low = fixed + (torch - fixed) * 0.75 + CONTEXT, high = fixed * 1.04 + (torch - fixed) * (s.guessed ? 1.5 : 1.3) + CONTEXT;
  return { parts, torch, total: torch + CONTEXT, low, high, says };
}

/** A straight line through measured peaks: [[batch, GB], ...]. Works for every model, because memory grows evenly with the batch. */
export function measured(peaks, batch) {
  const n = peaks.length, mx = peaks.reduce((a, p) => a + p[0], 0) / n, my = peaks.reduce((a, p) => a + p[1], 0) / n, sxx = peaks.reduce((a, p) => a + (p[0] - mx) ** 2, 0);
  if (n < 2 || !sxx) stop("--peaks needs two different batch sizes with the GB each one took, such as 8:3.1,16:5.2");
  const each = peaks.reduce((a, p) => a + (p[0] - mx) * (p[1] - my), 0) / sxx, base = my - each * mx;
  if (each <= 0) stop("The bigger batch took no more memory, so these peaks can't be right, or the memory isn't from the batch");
  const total = base + each * batch, far = batch > 4 * Math.max(...peaks.map((p) => p[0]));
  return { base, each, total, low: total * 0.95, high: total * (far ? 1.15 : 1.07), says: [`a line through ${n} measured peaks: ${base.toFixed(2)} GB and ${each.toFixed(3)} GB for each item in the batch`, ...(far ? ["the batch is far outside of what was measured"] : [])] };
}

/** `free`: GB there are. The verdict: "fits", "tight" or "no". */
export const verdict = ({ low, high }, free) => (high <= free ? "fits" : low <= free ? "tight" : "no");
/** The biggest batch whose careful estimate still fits, or 0. */
export function biggest(of, free, most = 65536) {
  let lo = 0, hi = 1;
  while (hi <= most && of(hi).high <= free) { lo = hi; hi *= 2; }
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (of(m).high <= free) lo = m; else hi = m; }
  return lo;
}
