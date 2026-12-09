# SA-44 · Extraction du texte des documents

Le service local `app.services.document_extraction.extract_text(path: Path)` lit
la couche texte des PDF et le corps des DOCX. Il retourne un `ExtractionResult`
avec le texte, des sections ordonnées et des diagnostics. Les sections contiennent
un `heading_path` et des blocs `TextBlock` ou `TableBlock`. Les tableaux fournissent
des lignes et leurs cellules dans l'ordre. `heading_page` et `page_number` utilisent
la numérotation du PDF à partir de 1. Ces champs valent `None` pour les DOCX.

| Statut | Signification |
|---|---|
| `complete` | Du texte a été récupéré sans problème détecté. |
| `partial` | Du texte a été récupéré et au moins un problème a été détecté. |
| `needs_ocr` | Le fichier semble contenir seulement des images utiles à l'extraction. |
| `unreadable` | Aucun texte exploitable. Le diagnostic précise la cause détectée, par exemple fichier vide, invalide ou protégé par un mot de passe. |

Les éléments de `issues` portent un `code` stable et un `page_number` lorsque la
page est connue. Les PDF mixtes conservent le texte des pages lisibles. Le service
détecte les titres numérotés de certains PDF et les tableaux dont les bordures
permettent de repérer les cellules. Les autres mises en page PDF sont restituées
sous forme de texte au mieux. Les titres DOCX utilisent les styles Word
`Title` et `Heading 1` à `Heading 9`. Le rendu ne couvre pas toutes les zones de
Word, notamment les en-têtes et les pieds de page. Le traitement des images par
OCR est reporté.

## SA-49 · Documents officiels

```python
from app.services.document_extraction import extract_text

result = extract_text(storage.path(stored_file_version["storage_key"]))
```

Le worker choisit la version courante publiée, applique sa politique aux
diagnostics, puis vérifie à nouveau la version et la publication avant de
persister le texte ou de remplacer les passages. SA-45 consomme les sections
et les blocs pour le découpage.

## SA-70 · Relevés privés

```python
from app.services.document_extraction import extract_text

result = extract_text(authorized_transcript_path)
```

SA-70 vérifie l'appartenance du fichier avant de résoudre le chemin. Le texte
et les lignes de tableau servent à préparer les données que le candidat peut
corriger. Les diagnostics permettent de signaler un relevé incomplet ou de
demander une copie numérique. Les fichiers et les résultats restent dans le
dossier privé et hors du corpus RAG.
