<p align="center">
  <img src="maximus/web/icon.png" width="140" alt="Maximus, a pixel penguin with a laurel wreath">
</p>

<h1 align="center">Maximus</h1>

<p align="center">A little emperor penguin who sits on your screen and does stuff on your PC.<br>by lwykq</p>

<p align="center">
  <a href="https://github.com/lwykq/maximus/releases/latest/download/Maximus-Setup.exe"><b>Download for Windows</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/lwykq/maximus/releases/latest/download/Maximus-Mac.zip"><b>Download for Mac</b></a>
</p>

<p align="center"><a href="https://t.me/lwykqs">Telegram</a> · <a href="https://www.youtube.com/@lwykq">YouTube</a></p>

![Maximus with a finished task](pictures/hello.png)

<sub>The pictures and videos here are from a demo, so the amount in them isn't real.</sub>

See him work (33 seconds, with sound):

https://github.com/user-attachments/assets/6493f1ee-8b43-4734-b82e-a7f702199db2

Maximus stays on top of your other windows. Click him, tell him what you want, and he tries to do it.

If you like him, give him a star at the top of this page. That helps other people find him.

He's free, but he thinks with Claude, and for that you need your own API key from Anthropic. They charge you for what he uses. You pick a daily limit, and it starts at $2.

This is unofficial. It's powered by Claude, but it's not made by, approved by or connected to Anthropic.

## Is he safe?

It's an app that can do things on your PC, so it's good to ask that first.

- Normally he asks before he deletes, installs or buys something. You can also make him ask before almost everything.
- Your mouse, your keyboard and your microphone are off for him until you turn them on.
- Everything he needs stays in his own folder. Delete it and he's gone. He doesn't need admin rights.
- All of his code is on this page, and GitHub builds the downloads from it. GitHub also signs a note for each download that says which code it was made from, so nobody can swap the file. [How to check a download](#check-a-download)
- Microsoft Defender found nothing in the Windows downloads. Check it yourself: right-click the file and pick **Scan with Microsoft Defender**.

He can still get things wrong, and what he needs to answer you goes to Anthropic. It's all in [Read this before you turn things on](#read-this-before-you-turn-things-on).

## Install

**Windows**

1. [Download Maximus-Setup.exe](https://github.com/lwykq/maximus/releases/latest/download/Maximus-Setup.exe) and open it. You'll probably see [a blue warning](#the-blue-warning). Click **More info** and then **Run anyway**.
2. Click through the setup and let it start him. The first time he gets his parts, that can take a few minutes.
3. When the penguin shows up, click him. He shows you where to get your key and where to paste it. Done.

He's in your Start menu after that, and you can remove him in the Windows settings. He doesn't need admin rights.

**Windows, without installing**

This video shows it in 45 seconds. The steps are below too.

https://github.com/user-attachments/assets/a8ed8a76-ab23-4dbd-86f9-f87780c681fb

1. [Download the zip](https://github.com/lwykq/maximus/releases/latest/download/Maximus-Windows.zip), right-click it and pick **Extract All**. Put the folder somewhere it can stay.
2. Open the folder and double-click **Start Maximus**. You'll probably see [a blue warning](#the-blue-warning). Click **More info** and then **Run anyway**.
3. Wait until the penguin shows up. The first time he gets his parts, that can take a few minutes. You don't have to install anything else.
4. Click him. He shows you where to get your key and where to paste it. Done.

After that there's a Maximus icon on your desktop. Click him to open, drag him to move.

### The blue warning

![Windows protected your PC](pictures/warning.jpg)

It doesn't mean Windows found a virus. It means Windows doesn't know who made this, and small projects get that a lot. Only click **Run anyway** if you got the file from this page.

If Windows says it found a **virus** or a **threat**, that's something else. Don't start him, delete the file and [tell me](https://github.com/lwykq/maximus/issues).

If it says **Smart App Control** blocked him, he can't run on your PC yet. Don't turn it off just for him.

### Check a download

With the [GitHub CLI](https://cli.github.com) you can see that GitHub made your file from this code:

```
gh attestation verify Maximus-Setup.exe --repo lwykq/maximus
```

That proves where the file comes from. It doesn't prove that the code has no mistakes.

### Mac

Read [this](#the-mac-version) first.

1. [Download the zip](https://github.com/lwykq/maximus/releases/latest/download/Maximus-Mac.zip) and open it.
2. Open **Install on Mac**. If macOS blocks it, go to System Settings, Privacy & Security, and click **Open Anyway**.
3. macOS asks for Screen Recording. He needs that to see your screen, so allow it, then quit him and open him again.

**What you need:** Windows 11 (that's what I tried him on) or a Mac, about 750 MB of space, and an Anthropic account with an API key. You put in at least $5 of credit there. Claude Max, Ultra and Team plans come with some API credit every month that you can use for this. Free and Pro don't. If he should use websites, you also need Chrome or Edge.

**New version?** Close him, download the new zip and copy everything over the old folder. Your chats and settings stay. With the installer or on a Mac, just run the new one.

**Moved his folder?** Double-click Start Maximus once, then his icon works again.

## What he can do

He works with your files, runs commands, searches the web, opens apps and controls your music. Before he edits or replaces one of your files, he puts the old version aside for 30 days. If he can't, he asks you first. That's in the normal mode. In Ask first and Auto edit he doesn't make copies.

![He asks before he runs something he isn't sure about](pictures/asks.png)

He can look at your screen, on all your monitors. So you can just ask "what does this error mean?".

He can use websites with his own blue cursor, so you keep your mouse. If you turn on **Hands**, he can use your other apps too, and your real mouse and keyboard if he has to.

Some other things:

- He coaches you while you play and says short tips.
- He remembers facts, to-dos and reminders, and he can run routines.
- He makes small widgets, like a clock. You can undo each one.
- Type `/senate` and a question. Three senators argue about it and then the Consul decides.
- He can try to play Minecraft and Geometry Dash. That's not tested in the real games yet, see below.

## What he costs

Every question costs a bit, and big jobs cost more. The number is always under the chat, and Menu, **Key & costs** shows each day.

When he reaches your daily limit, he stops until tomorrow. You can change it or turn it off. It's his own count, so also set a spending limit in the [Claude Console](https://platform.claude.com/) to be safe.

You can pick the model next to the text box. Haiku is the cheapest, Fable costs the most.

## Keys (Windows)

| Keys | What happens |
|---|---|
| Ctrl+Alt+C | show or hide him |
| Ctrl+Alt+S | ask about your screen |
| Ctrl+Alt+L | start or stop Live, that's when he watches your screen |
| Ctrl+Alt+V | talk instead of type |
| Ctrl+Alt+H | captions that your clicks go through |
| Ctrl+Alt+X | stop everything |
| Esc | get your mouse and keyboard back while he's using them |

## Talking to him

On Windows he can listen for the name "Maximus". You turn that on in Menu, Voice. He only understands English.

He needs two speech models for it, about 1 GB together. They don't come with the app and nothing gets downloaded until you press **Get them** in the same menu. Without them you can still use Ctrl+Alt+V, and he talks with your computer's normal voice.

## The Mac version

Nobody has used it on a real Mac yet, so it might not work. He can't use your mouse and keyboard there or listen for his name, and the keys above don't exist.

## Read this before you turn things on

He can do a lot on your PC, so here's what goes where.

### What goes to Claude

Your chats, the files he reads, what his commands print, and pictures of your screen when he looks. All of that goes to Anthropic with your own key. I don't get any of it. Your chats, memories and settings are saved in his `data` folder on your computer.

Your key is locked with your Windows login, or the Keychain on a Mac. The commands he runs can't see it.

### Your screen

He looks when you ask or when he needs it for a task. While Live is on, he keeps looking. There's also a setting called **Always watch my screen**, which is off at first. With that on, he films about 4 pictures a second. The last 30 seconds stay in memory and don't get saved, and a few of those pictures go to Claude when you talk to him.

He sees whatever is on your screen, so close private stuff first. If you set **The Eye** to Closed, no pictures of your screen go to him, not even when he clicks or types with Hands on. He can still read the words in a window, like the names of the buttons. He can't play games or coach you until you open it again.

### Your microphone

Off until you turn on listening for his name. Then it stays on. The sound gets turned into words on your PC and isn't sent anywhere. If you didn't say his name, the words are thrown away. If you did, what you said goes to Claude as text. Ctrl+Alt+V is different, that's the voice typing from Windows.

### Your mouse and keyboard

Off until you turn on **Hands**. That's Windows only. Esc or Ctrl+Alt+X stops him. He has a list of online games with anti-cheat, like Fortnite and Valorant, and he won't touch the mouse or keyboard in those.

### When he asks

Normally he just does small things, and asks before big ones like spending money, deleting something, installing something or anything with your accounts. He's told to never type passwords or card numbers, so you do that part.

You can also pick **Ask first**, then he asks before almost everything. With **Auto edit** he changes files without asking. With **Allow all** only spending money still asks. In that mode nothing stops a mistake or a trick on a website.

He can get things wrong in every mode. Keep backups of files you care about.

### Phones and other computers

Off until you turn it on. Every device needs a code once and you can remove it again. The connection in your home network isn't encrypted, so don't use it on public Wi-Fi.

### Grok and Twilio

You can add Grok as a backup for Claude, and Twilio so he can call you. You need your own keys for that, and those companies can charge you too. They get whatever goes through them.

## What isn't tested yet

- the Mac version on a real Mac, with a person in front of it
- playing the real Minecraft and Geometry Dash. So far that was only tried in pretend copies of the games. If you want to try it, use a Minecraft world you don't care about.
- calls with Twilio, Grok, and using him from a phone

If something breaks, open an [issue](https://github.com/lwykq/maximus/issues) and write what you did and what happened. Check your screenshots for private stuff first, and never post your key.

## Removing him

Turn off **Start with Windows** in Menu, Settings if you used it, close him and delete his folder and the icon on your desktop. Your chats and settings are in there too, so they go with it. Then delete the key in the Claude Console.

## More from me

- [Culprit](https://github.com/lwykq/culprit): your PC lags, you press a key, and it tells you who did it.
- [Whenever](https://github.com/lwykq/whenever): type one sentence, and your PC does it from then on.
- [Squadfall](https://github.com/lwykq/squadfall): my Minecraft mod. You get a lobby with your friends instead of the main menu.

## Rights

Free to download and use, also at school or work, and you can change your own copy. Please don't upload him somewhere else or sell him. The details are in [LICENSE](LICENSE).

[uv](https://github.com/astral-sh/uv), the tool that sets him up, is by Astral (MIT). The speech models aren't mine either. His voice is [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0). His hearing is [Parakeet](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA (CC BY 4.0), in the [ONNX version by istupakov](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx).
