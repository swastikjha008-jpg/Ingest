export const LANGUAGES = ["cURL", "JavaScript", "Python"] as const;
export type Language = typeof LANGUAGES[number];

export const REQUESTS: Record<Language, string> = {
  cURL: `curl https://api.ingest.example/v1/convert \\
  -H "Authorization: Bearer YOUR_API_KEY" \\
  -F "document=@retrieval-field-guide.txt" \\
  -F "format=jsonl" \\
  -F "chunk_size=512"`,
  JavaScript: `const form = new FormData();
form.set("document", file);
form.set("format", "jsonl");
form.set("chunk_size", "512");

const response = await fetch("https://api.ingest.example/v1/convert", {
  method: "POST",
  headers: { Authorization: "Bearer YOUR_API_KEY" },
  body: form,
});
const result = await response.json();`,
  Python: `import requests

with open("retrieval-field-guide.txt", "rb") as document:
    result = requests.post(
        "https://api.ingest.example/v1/convert",
        headers={"Authorization": "Bearer YOUR_API_KEY"},
        files={"document": document},
        data={"format": "jsonl", "chunk_size": 512},
    ).json()`,
};

export const RESPONSE = `{
  "status": "completed",
  "source": "retrieval-field-guide.txt",
  "format": "jsonl",
  "chunks": [
    {
      "id": 1,
      "text": "Retrieval starts with a question your users actually ask."
    }
  ]
}`;
