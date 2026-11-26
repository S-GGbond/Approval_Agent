import { Client } from 'ssh2';

export function launchAgentOverSsh({ host, port = 22, username, password, privateKey, serverUrl, token }) {
  return new Promise((resolve, reject) => {
    const conn = new Client();
    const auth = { host, port, username };
    if (privateKey) auth.privateKey = privateKey;
    else if (password) auth.password = password;
    else return reject(new Error('password or privateKey required'));

    conn
      .on('ready', () => {
        const cmd = [
          'command -v approval-agent >/dev/null 2>&1',
          `&& approval-agent serve --server ${shellQuote(serverUrl)} --token ${shellQuote(token)}`,
          `|| (command -v npx >/dev/null 2>&1 && npx -y @approval-hub/agent serve --server ${shellQuote(serverUrl)} --token ${shellQuote(token)})`,
          `|| echo "APPROVAL_AGENT_MISSING"`,
        ].join(' ');
        conn.exec(`nohup sh -c ${shellQuote(cmd)} >/tmp/approval-agent.log 2>&1 &`, (err, stream) => {
          if (err) {
            conn.end();
            return reject(err);
          }
          stream.on('close', () => {
            conn.end();
            resolve({ ok: true });
          });
          stream.resume();
        });
      })
      .on('error', reject)
      .connect(auth);
  });
}

function shellQuote(s) {
  return `'${String(s).replace(/'/g, `'\\''`)}'`;
}