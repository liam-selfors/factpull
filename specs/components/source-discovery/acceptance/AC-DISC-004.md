# AC-DISC-004

Covers: R-DISC-003
Kind: generated-test

```gherkin
Given a workspace w with no directory named "missing"
When discover([w/missing], [], w) is called
Then it raises DiscoveryError whose message contains "missing"
```
