from ..registry import Module
from ..bot_calls import tick


class BotCalls(Module):
    id='bot_calls'
    name='Bot çağırma'
    description='Yetkili kişiler özelden !gel ile botu çağırır, !git ile geri gönderir. Çağrıldığı oda boşalınca bot geri döner.'
    order=3
    enabled=True
    fields=[]

    def process(self,ctx,settings):tick(ctx)
    def disabled(self,ctx):tick(ctx)


MODULE=BotCalls()
