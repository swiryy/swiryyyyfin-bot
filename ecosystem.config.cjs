module.exports = {
  apps: [
    {
      name: "swiryyyyfin-bot",
      script: "main.py",
      interpreter: "./.venv/bin/python",
      cwd: "/opt/swiryyyyfin-bot",
      autorestart: true,
      watch: false,
      max_memory_restart: "200M",
      env: {
        PYTHONUNBUFFERED: "1",
      },
    },
  ],
};
