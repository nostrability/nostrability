---
name: Long Form Note [NIP-23] Positive Interoperability Tracker
about: Track application support for Long Form Notes (NIP-23)
title: 'Long Form Note [NIP-23] Positive Interoperability Tracker'
labels: ['NIP-23', 'long-form-notes', 'interoperability', 'tracker']
assignees: ''

---

**Spec:** https://github.com/nostr-protocol/nips/blob/master/23.md

## Application Support Matrix

**app**|**View**|**Publish**|**comment**
-----|-----|-----|-----
https://untype.app/||✅|can cross-post to ghost|
comet.md |❌ | ✅ ||
[Texstr](https://www.texstr.org/)|✅  | ✅ ||[supports LaTex](https://github.com/nostrability/nostrability/issues/146#issuecomment-3053102700)
notestack.com | ✅ | ✅ | |
yakihonne|✅|✅|| web and mobile
habla.news|✅|✅||
highlighter|✅|✅||
[Primal iOS](https://github.com/PrimalHQ/primal-ios-app)|✅ |✅|[Primal article overview](https://njump.me/nevent1qqsdxku9htc2pwfdcdqw9vqt7k2ukqvr9g852y6qlsgccntw6eldwpspzemhxue69uhhyetvv9ujuurjd9kkzmpwdejhgqghwaehxw309aex2mrp0yhxxatjwfjkuapwveukjqg5waehxw309aex2mrp0yhxummnw3ezucn8qyxhwumn8ghj7mn0wvhxcmmv0atfdj)|
[Primal Android](https://github.com/PrimalHQ/primal-android-app)|✅|✅||

## Testing Criteria

### View Support
- [ ] Display article title and content
- [ ] Render markdown formatting
- [ ] Handle image and media embeds
- [ ] Show author information
- [ ] Display publication timestamp
- [ ] Navigate between articles

### Publish Support
- [ ] Create new long-form articles
- [ ] Edit existing articles
- [ ] Set article title and summary
- [ ] Add tags and categories
- [ ] Preview before publishing
- [ ] Handle draft management

### Additional Features
- [ ] Comment system integration
- [ ] Search within articles
- [ ] Cross-posting capabilities
- [ ] LaTeX/mathematical notation support
- [ ] Export/import functionality
- [ ] Mobile-responsive design

## How to Test

1. **View Testing**: Open known long-form note events in the application
2. **Publish Testing**: Create and publish a new article through the interface
3. **Interoperability**: Verify articles created in one app display correctly in others

## Contributing

To update this tracker:
1. Test the application against the criteria above
2. Update the support matrix with ✅ for supported, ❌ for not supported, ⚠️ for partial support
3. Add relevant comments about implementation details or limitations
4. Include links to documentation or examples where helpful