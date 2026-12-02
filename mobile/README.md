# Auren Mobile — baseline de reaproveitamento

Primeiro marco: reproduzir a compilação do assistente Android original, antes de alterar interface, idioma, identidade, memória ou roteamento. Esta pasta ainda não contém um aplicativo Auren.

- Upstream: [judejulius/jarvis](https://github.com/judejulius/jarvis/tree/c4926981c5902c3d80334621b1dc08cd6a9f6aab).
- Revisão fixada: `c4926981c5902c3d80334621b1dc08cd6a9f6aab`.
- [Licença MIT original](https://github.com/judejulius/jarvis/blob/c4926981c5902c3d80334621b1dc08cd6a9f6aab/LICENSE): copyright Mohammad Joud Julius, 2026. Preservar integralmente o aviso ao incorporar código; revisar separadamente as licenças de dependências, modelos e imagens antes de distribuir.
- [CI do upstream no mesmo SHA](https://github.com/judejulius/jarvis/actions/runs/46366049118): check build success observado em 02/12/2026. É evidência do upstream, não do Auren Mobile nem de hardware do proprietário.
- Código consultado: manifest, build.gradle.kts, Settings.kt, BootReceiver.kt, SystemVoice.kt, Lexicon.kt e configuração de rede. Revisão parcial, não auditoria completa.

## Escolhas

Preservar a base Android Kotlin com view binding e layouts XML em vez de reescrever a interface em Compose. O projeto usa SDK 35 (minSdk 26), Gradle 8.11.1 e sherpa-onnx 1.13.8 (download com SHA-256 declarado). O reconhecimento e o parser original não dão suporte ao PT-BR; idioma e palavra de ativação precisam de validação específica. Não confundir a palavra de ativação customizável com suporte garantido a uma palavra nova em português.

## Baseline reproduzível

O workflow dedicado `../.github/workflows/mobile-upstream-baseline.yml` roda exclusivamente em GitHub-hosted Ubuntu e na branch de experimento. Obtém apenas o código público no SHA fixado, sem checkout do Auren, sem credenciais pessoais, sem runner Windows e sem chamada a modelos de IA. Executa assembleDebug, testDebugUnitTest e lintDebug. Não compila o runtime llama.cpp nativo opcional nem testa modelos de voz reais. Os APKs são artefatos de inspeção, não distribuição aprovada.

## Critérios para seguir

1. Conferir resultado e logs da compilação independente. Falha ou ausência de run não equivalem a sucesso.
2. Revisar permissões, componentes exportados, dados enviados aos modelos, armazenamento de credenciais e execução de efeitos; não ativar acessibilidade, contatos, chamadas, Termux ou microfone contínuo na primeira candidata sem revisão e consentimento específico. O código original tem permissões e integrações sensíveis que não serão liberadas automaticamente.
3. Adaptar identidade e applicationId para instalação isolada, preservar os avisos de licença, utilizar o parser/execução existente para comandos explícitos em PT-BR e manter o núcleo Windows intacto. Não inventar segundo executor do desktop.
4. Testar APK e recursos locais no Android com autorização do proprietário. Conexão remota autenticada e sincronização de memória são trabalhos separados.

Não há merge, alteração de política do runner, publicação, teste Live ou alteração de dados pessoais nesta tarefa.
