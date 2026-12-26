// Short-lived CPU inference. No network listener, no student data on disk.
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
const root = resolve(".local-model");
const { getLlama, LlamaChatSession } = await import(
  pathToFileURL(resolve(root, "node_modules/node-llama-cpp/dist/index.js")).href
);
const llama = await getLlama({ gpu: false, build: "never" });
const model = await llama.loadModel({ modelPath: resolve(root, "qwen.gguf") });
const context = await model.createContext({ contextSize: 8192, threads: 4 });
const chat = new LlamaChatSession({ contextSequence: context.getSequence() });
let prompt = "";
process.stdin.setEncoding("utf8");
for await (const chunk of process.stdin) prompt += chunk;
const input = JSON.parse(prompt);
const grammar = await llama.createGrammarForJsonSchema({
  type: "object",
  properties: input.properties || { choice: { enum: input.options } },
});
const result = await chat.prompt(input.prompt, {
  maxTokens: input.properties ? 1024 : 32,
  temperature: 0,
  grammar,
});
const reply = input.properties ? grammar.parse(result) : grammar.parse(result).choice;
console.log(JSON.stringify({ reply }));
await context.dispose();
await model.dispose();
