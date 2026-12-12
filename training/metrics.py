"""Classification metrics computed from real predictions (no PyTorch import)."""

CLASSES = ('normal', 'violent')


def classification_metrics(actual, predicted, classes=CLASSES):
    n = len(classes)
    cm = [[0] * n for _ in range(n)]
    for a, p in zip(actual, predicted):
        cm[a][p] += 1
    total = sum(map(sum, cm))
    per_class = {}
    for i, name in enumerate(classes):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(n)) - tp
        fn = sum(cm[i]) - tp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[name] = {'precision': precision, 'recall': recall, 'f1': f1, 'support': sum(cm[i])}
    return {'samples': total,
            'accuracy': sum(cm[i][i] for i in range(n)) / total if total else 0.0,
            'macro_f1': sum(c['f1'] for c in per_class.values()) / n,
            'per_class': per_class,
            'confusion_matrix': cm,
            'confusion_matrix_layout': 'rows = actual, columns = predicted',
            'class_order': list(classes),
            # Keys kept from the original metrics file
            'precision_violent': per_class[classes[-1]]['precision'],
            'recall_violent': per_class[classes[-1]]['recall'],
            'f1_violent': per_class[classes[-1]]['f1']}


def format_metrics(m):
    cm = m['confusion_matrix']
    lines = [f"samples {m['samples']}  accuracy {m['accuracy']:.3f}  macro F1 {m['macro_f1']:.3f}"]
    for name, c in m['per_class'].items():
        lines.append(f"  {name:<8} precision {c['precision']:.3f}  recall {c['recall']:.3f}  F1 {c['f1']:.3f}  support {c['support']}")
    lines.append(f"  confusion matrix (rows actual, cols predicted; {'/'.join(m['class_order'])}): {cm}")
    return '\n'.join(lines)
