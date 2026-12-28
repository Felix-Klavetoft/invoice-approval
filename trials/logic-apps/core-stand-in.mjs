import { createServer } from "node:http";

const port = Number(process.argv[2]);

createServer(async (request, response) => {
  const chunks = await request.toArray();
  const email = JSON.parse(Buffer.concat(chunks).toString());
  console.log(`${request.method} ${request.url} ${email.id}`);
  response.writeHead(202, { "Content-Type": "application/json" });
  response.end(JSON.stringify({ result: "handed in", email: email.id }));
}).listen(port, "127.0.0.1");
