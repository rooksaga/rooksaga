# Report a security problem

Please do not write it into a public issue. Use the private form instead: open the [Security page](https://github.com/rooksaga/rooksaga/security) of this repository and choose "Report a vulnerability". Only the maintainers can read it.

Say which version you use (it is at the end of the menu behind your name), what somebody could do, and the steps to see it. Leave out passwords, keys and real data of your installation.

Rooksaga is a young project that is made in free time. There is no promise how soon an answer comes and no reward. A repair goes into the newest version only.

# What protects an installation

[ARCHITECTURE.md](ARCHITECTURE.md) says how it is built. In short: the application has few rights on the server, keys of connected tools are encrypted, a page runs only its own scripts, refused sign-ins are written down for administrators, and an assistant suggests while a person decides. An administrator can let one assistant save what its person accepted in a talk.

What only you can do: put it behind https, give each connected tool a key that can only read, keep a backup somewhere else, and keep the recovery key apart from it.
