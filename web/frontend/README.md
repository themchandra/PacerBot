# PacerBot dashboard

Follow [the simulation guide](../README.md) to build, test and launch.
The React dashboard uses relative URLs. Vite proxies development requests
to the loopback API. The built dashboard is served directly by FastAPI.
The UI hides outdated readings and disables commands on connection loss.
