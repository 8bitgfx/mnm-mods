# Debug a training

**It crashed.** `LAB log <name>`: the end of the log, the error, and the last line of your own code in it.

**It runs but something is off.** Don't tune it. Let the doctor look, in the project's own Python (it needs torch there and installs nothing):

```
python <skill folder>/torchdoctor.py template > adapter.py     # then fill in your model, loss and loader
python <skill folder>/torchdoctor.py check adapter.py --device cuda
```

It reserves nothing: `LAB lease take --gb <GB> --who "doctor"` first, or use `--device cpu`. Copy nothing into the adapter: import the project's own code, or the doctor examines a healthy copy.

| It says | What it means | First thing to do |
| :--- | :--- | :--- |
| can't overfit one batch | The model can't even learn 1 batch by heart. Nothing else matters yet | Loss gets the right things? Softmax twice? Graph cut by `.detach()` or `.item()`? |
| loss at the start is off | Not what guessing would give (`ln(classes)`) | Initialization of the last layer, label range, reduction |
| no gradient, unused or frozen parameters | They are in the model but never learn | Missing in the optimizer, `requires_grad`, a branch never called |
| gradients explode or vanish | Norms grow or die through the layers | Clip, warm up, normalize, residuals |
| updates too big or too small | Healthy is about 1/1000 of the weight per step | Learning rate, by a factor of 3 to 10 |
| dead units | Neurons that never fire | Lower learning rate, other activation, bias |
| loader is slow | The GPU waits for data | More workers, `pin_memory`, decode once and keep it |
| not shuffled | Same order each epoch, or sorted by class | `shuffle=True` |
| validation in train mode | Dropout and BatchNorm on during evaluation | `model.eval()` and `torch.no_grad()` |
| the outputs are already probabilities | A softmax sits before a loss that has its own | Give the loss the raw outputs |
| the model sees the future | A language model without a causal mask, or targets not shifted | Mask, and shift by one |
| one example depends on the others | Reshape or view mixes the batch | `transpose`, not `view` |
| labels look wrong | Out of range, all the same, or not fitting | Look at the examples |
| overflow | nan or inf in mixed precision | bf16, or a `GradScaler`; find the first layer it names |

Fix the first finding and run it again: one bug often causes several.

**During a long run** the same signs, printed as JSON lines that the lab reads as progress:

```python
import sys; sys.path.insert(0, "<skill folder>")
from torchdoctor import Probe
probe = Probe(model, optimizer, every=50, total=5000)
# after optimizer.step():  probe.log(step, loss=loss, val_loss=None)
```

**The curve says**
- Climbs again: learning rate too high, or no clipping. Go back to the last good checkpoint.
- Flat from the start: a bug, so the doctor. Flat after falling: lower the learning rate, or it is done.
- Validation turns while training falls: overfitting. The lab names the best step. Stop earlier, more data, regularization.
- Slower than before: heat or power limit (`LAB gpu`), a full disk, a leak in memory, somebody else on the card.
- Too good at once: a leak. See [leaks.md](leaks.md).

**nan:** the first step where it shows is all that matters. Check inputs and labels of that batch, then fp16, log or division by zero, then the learning rate.
