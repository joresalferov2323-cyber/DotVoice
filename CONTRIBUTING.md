# Contributing to DotVoice

DotVoice is a new, independent beta. Contributions and reproducible feedback are welcome. Read the [README](README.md) ([Русский](README.ru.md)) and [third-party notices](THIRD_PARTY.md) before making changes.

## Report an issue

Open an issue with the DotVoice version, Windows version, ChatGPT desktop app version and interface language, steps to reproduce, expected result and actual result. For recognition issues, say whether the problem was a missed activation or a false activation, and describe the noise conditions. Do not send recordings, private activation phrases, conversation transcripts, account identifiers, credentials or unredacted logs. Use a neutral test phrase in examples.

## Make changes

1. Discuss large changes in an issue before starting; keep pull requests focused and describe how to reproduce and verify the change.
2. For the offline unit tests, use Python 3.12 and install `numpy==2.3.5 scipy==1.17.0`. Run `python -m unittest discover -s tests -v`. This suite does not launch ChatGPT, access microphones, download models, or send requests to servers (the connectivity tests use fakes).
3. For desktop integration, follow the Windows instructions in the README. Verify that only the configured chat is selected, uncertain launches fail safely, and the listener pauses during calls. Never disable antivirus or bypass service access restrictions.
4. Do not commit credentials, settings, raw or derived voice samples, logs, personal data, unlicensed models or generated binary releases.

By contributing code you agree that it can be distributed under this repository's MIT license. Preserve applicable third-party notices. Do not include third-party materials that you lack the right to redistribute.

## Русский

Сообщайте версию программы, Windows и ChatGPT, язык интерфейса, шаги воспроизведения и ожидаемый результат. Не прикладывайте личные записи голоса, фразы активации, переписку, пароли или логи без удаления персональных данных. Перед изменениями запускайте `python -m unittest discover -s tests -v` с указанными выше тестовыми зависимостями.
