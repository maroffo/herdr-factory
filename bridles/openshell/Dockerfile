FROM node:22-bookworm-slim

RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates git coreutils \
  && rm -rf /var/lib/apt/lists/* \
  && npm install -g @earendil-works/pi-coding-agent \
  && ln -sf /usr/local/bin/node /usr/bin/node \
  && groupadd -g 1500 sandbox \
  && useradd -u 1500 -g 1500 -d /sandbox -m -s /bin/sh sandbox \
  && mkdir -p /sandbox/.pi/agent \
  && node -e 'const fs=require("fs");fs.writeFileSync("/sandbox/.pi/agent/models.json",JSON.stringify({providers:{astra:{name:"Astra",baseUrl:"https://chatgpt.com/backend-api/codex",api:"openai-responses",apiKey:"$CODEX_TOKEN",headers:{"OpenAI-Beta":"responses=experimental",originator:"pi"},models:[{id:"gpt-6.3-astra",name:"GPT-6.3 Astra",reasoning:true,input:["text"],contextWindow:272000,maxTokens:128000}]}}},null,2)+"\n")' \
  && chown -R 1500:1500 /sandbox

USER 1500:1500
WORKDIR /sandbox
ENV HOME=/sandbox
ENV PI_CODING_AGENT_DIR=/sandbox/.pi/agent
