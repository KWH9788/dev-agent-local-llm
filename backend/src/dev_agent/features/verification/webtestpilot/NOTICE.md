# WebTestPilot

Adapted from [Element](https://github.com/code-philia/WebTestPilot/blob/26ed5ad8f4f4325bfb47c44e2c796ad2dd6cc559/webtestpilot/src/webtestpilot/data_models/element.py)
by the code-philia WebTestPilot contributors, Xiwen Teoh, Yun Lin, Duc-Minh Nguyen,
Ruofei Ren, Wenjie Zhang and Jin Song Dong. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This adaptation retains selected observation fields, adds validation and removes
the original hierarchy, screenshots, extraction methods and inference clients.
The local adapter is separate. No benchmark, weights or upstream service configuration
are bundled. The backend supplies its pinned Pydantic and code model transport.
