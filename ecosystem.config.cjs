module.exports = {
  apps: [
    {
      name: "ai-virtual-hq",
      script: "server.py",
      interpreter: "python3",
      args: "-u",
      cwd: __dirname,
      instances: 1,
      autorestart: true,
      watch: false,
      max_memory_restart: "300M",
      env: {
        TZ: "Asia/Makassar",
        PYTHONUNBUFFERED: "1",
        // Alamat publik media untuk Meta; tunnel "luxvite-media" hanya meneruskan /media/ dan /oauth/meta/callback.
        HQ_PUBLIC_URL: "https://media.ammang.my.id",
      },
    },
  ],
};
