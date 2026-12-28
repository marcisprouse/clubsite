from decimal import Decimal, InvalidOperation
from django.core.exceptions import ObjectDoesNotExist
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from .models import Balance
from django.views.generic import ListView, TemplateView


# Create your views here.
class BalanceListView(ListView):
    queryset = Balance.objects.all().order_by('cert')

    context_object_name = 'certs'

    template_name = 'dues/balance_list.html'


@method_decorator(never_cache, name='dispatch')
class BalanceDetailView(TemplateView):

    template_name = 'dues/balance_detail.html'

    def get_context_data(self, **kwargs):

        context = super().get_context_data(**kwargs)
        try:
            certificate = self.request.user.my_profile.member_coyote_lakes_qualifying_address
            if not certificate:
                return context
            record = Balance.objects.get(cert=certificate.certificate_number)
        except (ObjectDoesNotExist, Balance.MultipleObjectsReturned):
            return context

        try:
            amount = Decimal(record.balance)
            if not amount.is_finite() or amount != amount.quantize(Decimal('0.01')):
                return context
        except InvalidOperation:
            return context

        context.update(balance=record, amount=format(amount, ',.2f'), owes=amount > 0)
        if amount > 0:
            address = certificate.member_coyote_lakes_address
            if address and address.street_number and address.route and str(address.street_number) != '18860':
                context['memo'] = f'{address.street_number} {address.route} - 2027 dues'
        return context
